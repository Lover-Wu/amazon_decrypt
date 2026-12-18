"""Read product variations published on the active Amazon product page."""
import json
import re

ASIN = re.compile(r"[A-Z0-9]{10}")
LABELS = {"color_name": "颜色", "size_name": "尺寸", "style_name": "款式", "configuration": "配置",
          "pattern_name": "图案", "capacity": "容量", "service_provider": "运营商", "product_grade": "成色", "edition": "版本", "flavor_name": "口味"}


def field(script, name):
    match = re.search(r'["\']' + name + r'["\']\s*:\s*', script)
    if match:
        try:
            return json.JSONDecoder().raw_decode(script, match.end())[0]
        except ValueError:
            pass


def extract_variants(page, product):
    current = product.get("asin")
    if not current:
        return
    variants = {current: {"asin": current, "options": {}, "current": True}}
    if product.get("price"):
        variants[current]["price"] = product["price"]
    overview = product.get("product_details", {}).get("商品概览", {})
    for key in ("颜色", "尺寸", "Color", "Size"):
        if overview.get(key):
            variants[current]["options"][{"Color": "颜色", "Size": "尺寸"}.get(key, key)] = overview[key]
    for node in page.eles("xpath://script[contains(., 'dimensionValuesDisplayData') or contains(., 'parentAsin')]", timeout=0):
        text = node.raw_text or node.attr("textContent") or ""
        parent = field(text, "parentAsin") or field(text, "parentASIN")
        mapping = field(text, "dimensionValuesDisplayData")
        if not isinstance(mapping, dict) or current not in mapping:
            continue
        if isinstance(parent, str) and ASIN.fullmatch(parent):
            product["parent_asin"] = parent
        dims = field(text, "dimensions")
        if not isinstance(dims, list):
            dims = []
        for asin, values in mapping.items():
            if not ASIN.fullmatch(asin) or not isinstance(values, list):
                continue
            row = variants.setdefault(asin, {"asin": asin, "options": {}})
            for i, value in enumerate(values[:12]):
                if isinstance(value, str) and value.strip():
                    axis = str(dims[i]) if i < len(dims) else ""
                    row["options"][LABELS.get(axis, axis or f"规格 {i+1}")] = value[:160]
        break
    for option in page.eles("css:#twister li[data-defaultasin], #twister li[data-asin], "
                            "#twister-plus-inline-twister li[data-asin], #twister option[value]", timeout=0):
        code = option.attr("data-defaultasin") or option.attr("data-asin") or (option.attr("value") or "").split(",")[-1]
        if not ASIN.fullmatch(code):
            continue
        variant = variants.setdefault(code, {"asin": code, "options": {}})
        name = option.attr("title") or option.text.strip()
        if not variant["options"] and name:
            variant["options"]["规格"] = name[:160]
        price = option.ele("css:.a-price:not(.a-text-price) .a-offscreen, .twister_swatch_price", timeout=0)
        if price and code != current:
            match = re.fullmatch(r"[$][\d,]+(?:[.]\d{2})?", (price.raw_text or price.text).strip())
            if match:
                variant["price"] = match[0]
    product["variants"] = list(variants.values())
