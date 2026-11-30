"""Titles and final cell contracts shared by every export (stdlib only)."""
from __future__ import annotations

from design_validation import DesignValidationError, first, ids, issue

TITLE_LIMIT = 150
PRECONDITION_LIMIT = 100


def precondition_cell(items):
    """Count exactly the text exported, including numbering and newlines."""
    texts = [str(value).replace("\r\n", "\n").replace("\r", "\n").strip()
             for value in items if str(value).strip()]
    if not texts:
        return "无"
    if len(texts) == 1:
        return texts[0]
    return "\n".join(f"{index}. {text}" for index, text in enumerate(texts, 1))


def _text(value, label, *, required=False):
    if not isinstance(value, str) or (required and not value.strip()):
        raise ValueError(f"{label}须为{'非空' if required else ''}文本")
    text = value.strip()
    if "\n" in text or "\r" in text:
        raise ValueError(f"{label}不能含换行；保留原意后精简重写")
    return text


def _join(parts):
    # Escape literal underscores so names/data remain intact and the number
    # of structural segments stays unambiguous. Escapes count toward 150.
    return "_".join(p.replace("\\", "\\\\").replace("_", "\\_") for p in parts if p)


def title_scope(data):
    """Inventory comes from the whole requirement, never from case counts."""
    scope = {}
    for index, requirement in enumerate(data["requirements"], 1):
        locations = requirement.get("title_locations", [])
        if not isinstance(locations, list):
            raise ValueError(f"requirements[{index}].title_locations 须为对象数组")
        for location in locations:
            if not isinstance(location, dict) or set(location) - {"menu", "page_module"}:
                raise ValueError(f"requirements[{index}].title_locations 含非法定位对象")
            menu = _text(location.get("menu", ""), "menu")
            page = _text(location.get("page_module", ""), "page_module")
            scope.setdefault(menu, set())
            if page:
                scope[menu].add(page)
    return scope


def compose_title(path, scope, case_type):
    if not isinstance(path, dict):
        raise ValueError("_title_path 须为对象")
    allowed = {"kind", "menu", "page_module", "element", "testpoint", "flow", "menus"}
    if set(path) - allowed:
        raise ValueError("_title_path 包含未知字段")
    kind = path.get("kind", "functional")
    if kind not in ("functional", "no_element", "cross_menu", "e2e"):
        raise ValueError("kind 须为 functional / no_element / cross_menu / e2e")
    if (kind == "e2e") != (case_type == "端到端用例"):
        raise ValueError("e2e 与用例类型须一致")
    point = _text(path.get("testpoint"), "testpoint", required=True)
    element = _text(path.get("element", ""), "element")
    menu = _text(path.get("menu", ""), "menu")
    page = _text(path.get("page_module", ""), "page_module")
    flow = _text(path.get("flow", ""), "flow")
    menus = path.get("menus", [])
    if not isinstance(menus, list) or any(not isinstance(v, str) or not v.strip() for v in menus):
        raise ValueError("menus 须为非空菜单名称数组")
    if kind in ("cross_menu", "e2e"):
        if not flow:
            raise ValueError("跨菜单/端到端须提供真实业务 flow")
        if menu or page or (kind == "e2e" and element):
            raise ValueError("跨菜单/端到端不强套单页面层级；端到端不强套元素")
        if kind == "cross_menu" and len(set(menus)) < 2:
            raise ValueError("跨菜单须列出至少两个真实菜单")
        if len(menus) != len(set(menus)) or any(v not in scope for v in menus):
            raise ValueError("menus 重复或未出现在需求 title_locations")
        return _join((flow, element, point))
    if flow or menus:
        raise ValueError("普通页面用例不使用 flow/menus")
    if kind == "functional" and not element:
        raise ValueError("有元素用例须提供 element；无元素时明确 kind=no_element")
    if kind == "no_element" and element:
        raise ValueError("no_element 不补造元素")
    if (menu or page) and (menu not in scope or (page and page not in scope[menu])):
        raise ValueError("定位未出现在需求 title_locations；不得由用例数量推断或补造层级")
    layers = []
    if menu and len([v for v in scope if v]) > 1:
        layers.append(menu)
    if page and len(scope.get(menu, set())) > 1:
        layers.append(page)
    return _join(layers + ([element] if element else []) + [point])


def _check_length(text, limit, code, location, errors):
    # Python len: Unicode code points; Chinese/Latin/digits/punctuation/spaces
    # and LF each count as one, not UTF-8 bytes or Excel display widths.
    if len(text) > limit:
        errors.append(issue(code, location, f"最终导出文本 {len(text)} 字符，超过 {limit}；精简重写或引用可定位数据，禁止截断或删除必需条件"))
    if any((ord(c) < 32 and c not in "\n\t") or 0xD800 <= ord(c) <= 0xDFFF for c in text):
        errors.append(issue("invalid_character", location, "含 XML 无法保留的字符；请明确修正，禁止导出时静默丢失"))


def prepare_titles(data, cases, tmps):
    errors = []
    meta = data.get("meta") or {}
    if not isinstance(meta, dict):
        raise DesignValidationError([issue("shape", "meta", "须为对象")])
    marker = meta.get("title_contract")
    if marker is not None and (type(marker) is not int or marker != 1):
        errors.append(issue("title_contract", "meta.title_contract", "新设计标题契约须为整数 1"))
    structured = marker == 1 or any("_title_path" in case["raw"] for case in cases)
    try:
        scope = title_scope(data)
    except ValueError as exc:
        errors.append(issue("title_scope", "requirements.title_locations", str(exc)))
        scope = {}
    seen = {}
    req_by_id = {first(r, "需求编号", "id", "requirement_id", "REQ"): r for r in data["requirements"]}
    tmp_by_id = {t["id"]: t for t in tmps}
    for index, case in enumerate(cases, 1):
        loc = f"cases[{index}] ({case['id']})"
        path = case["raw"].get("_title_path")
        if structured:
            try:
                expected = compose_title(path, scope, case["case_type"])
                related = {rid for tid in case["testpoints"] for rid in ids(tmp_by_id[tid]["requirement_id"])}
                linked_scope = title_scope({"requirements": [req_by_id[rid] for rid in related]})
                menu, page = path.get("menu", "").strip(), path.get("page_module", "").strip()
                if (menu or page) and (menu not in linked_scope or (page and page not in linked_scope[menu])):
                    raise ValueError("定位与本用例 TMP→REQ 的实际需求不对应")
                if any(menu not in linked_scope for menu in path.get("menus", [])):
                    raise ValueError("跨菜单路径须由本用例关联的需求承接")
                if case["title"] != expected:
                    errors.append(issue("title_path", loc + ".用例标题", f"与结构化路径不一致，应为：{expected}"))
                case["testpoint"] = path["testpoint"].strip()
            except (ValueError, TypeError) as exc:
                errors.append(issue("title_path", loc + "._title_path", str(exc)))
        else:
            # Existing schema-v1 datasets remain readable. New design must
            # supply paths; never reconstruct historical hierarchy from titles.
            case["testpoint"] = case["title"].rsplit("_", 1)[-1]
        title = case["title"]
        _check_length(title, TITLE_LIMIT, "title_length", loc + ".用例标题", errors)
        _check_length(precondition_cell(case["preconditions"]), PRECONDITION_LIMIT,
                      "precondition_length", loc + ".preconditions → 用例内容", errors)
        if structured and title in seen:
            errors.append(issue("duplicate_title", loc + ".用例标题",
                                f"与 {seen[title]} 重名；按真实场景条件消歧，不添加空模块或无意义序号"))
        seen[title] = case["id"]
    if errors:
        raise DesignValidationError(errors)


def title_contract_summary(data):
    structured = (data.get("meta") or {}).get("title_contract") == 1 or any(
        "_title_path" in c for c in data.get("cases", []))
    return {
        "mode": "structured" if structured else "legacy_unstructured",
        "title_limit": TITLE_LIMIT, "precondition_cell_limit": PRECONDITION_LIMIT,
        "counting": "Unicode code points including separators, spaces, numbering and LF",
        "notice": "" if structured else "历史 schema-v1 保留原题；未验证菜单/页面层级。新设计须设置 meta.title_contract=1 并提供需求定位清单和 _title_path；不得从旧标题猜测层级。",
    }


def validate_export_sheet(sheet, layout, aliases, norm):
    """Inspect rendered cells, including user aliases, before writing files."""
    errors = []
    for row_index, row in enumerate(sheet["rows"], 2):
        for column, value in enumerate(row):
            header = sheet["columns"][column]
            canonical = aliases.get(norm(header), header)
            location = f"{sheet['name']}!行{row_index} 列{column + 1} ({header})"
            if canonical == "用例标题" and value:
                _check_length(str(value), TITLE_LIMIT, "title_length", location, errors)
            if (canonical == "前提条件" or
                    (layout == "horizontal" and header == "用例内容" and row[4] == "前提条件")):
                _check_length(str(value), PRECONDITION_LIMIT, "precondition_length", location, errors)
    if errors:
        raise DesignValidationError(errors)
