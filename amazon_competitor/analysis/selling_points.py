"""Group English listing claims and keep the original evidence per ASIN."""

from collections import defaultdict
from dataclasses import dataclass
import re
import unicodedata


THEME_PATTERNS = {
    "安装简便": r"easy (?:to assemble|assembly|installation|setup)|(?:quick|fast|simple|simplified|hassle free) (?:assembly|installation|setup)|(?:pre )?labeled (?:parts|hardware|components)|numbered (?:parts|components)",
    "内置供电与充电": r"(?:built in )?(?:charging (?:station|ports?)|(?:power|ac|usb) outlets?)|usb(?: [ac])? (?:charging )?ports?",
    "LED 或 RGB 灯光": r"(?:led|rgb) (?:lights?|lighting|(?:light )?strips?)|light strips?",
    "收纳空间": r"storage (?:options|solutions?|space|shelves|drawers|bags?)|(?:built in|integrated|ample|extra) storage|\b(?:drawers?|shelf|shelves)\b",
    "左右换向安装": r"\breversible\b|interchangeable side modules|(?:mount|install|fixed) (?:on )?(?:the )?(?:left or right|either side)",
    "L 形或转角布局": r"\bl shap(?:e|ed)\b|corner (?:desk|workstation|layout)",
    "稳固与防晃": r"(?:reinforced|sturdy|stable|heavy duty|strong) (?:metal |steel )?(?:structure|frame|construction)|(?:anti|no|free(?: of)?) wobbl(?:e|ing)|wobble free|rock solid|reinforce(?:d|ment) (?:crossbars|struts)",
    "宽敞使用面积": r"(?:wide|deep(?:er)?|extra deep|larger|roomy|spacious|oversized|expansive) (?:desktop|work surface|surface|desktop space|workspace|work space)|(?:fits?|accommodates?|room for|space for) (?:up to )?(?:two|dual|multiple) monitors?",
    "腿部空间": r"\blegroom\b|(?:open leg|open bottom) design",
    "桌面升降": r"(?:height adjustable|adjustable height) (?:standing )?(?:desk|workstation)|(?:standing desk|desk height|electric lift|adjustable height$)|(?:height adjustment from|sit stand)",
    "高度记忆预设": r"(?:height|memory) presets?|save (?:up to )?(?:(?:\d+|two|three|four) )?(?:preferred )?height settings",
    "防碰撞保护": r"\banti collision\b",
    "挂板收纳": r"\bpegboards?\b",
    "线材整理": r"cable (?:management|channels?|organizers?)",
    "头戴耳机挂钩": r"(?:headphone|headset) hooks?",
    "主机托架": r"(?:cpu|tower|pc) stands?",
    "多场景使用": r"versatile (?:design|desk|for)|(?:multi purpose|multipurpose) (?:room|desk|design)|(?:home office|work(?:ing)?) and (?:gaming|studying)",
    "环保材料或认证": r"\bfsc certified\b|\blow voc\b|recycled (?:materials?|plastic|fabric)",
    "工程木材": r"\b(?:engineered wood|particleboard|mdf)\b",
    "不锈钢材质": r"\bstainless steel\b",
    "多种配色": r"(?:variety of styles and colors|multiple colou?rs|colou?r options|available in \d+ colou?rs)",
    "紧凑包装": r"(?:compact|small|simplified) packag(?:e|ing)|package is in small volume",
    "防水或防泼溅": r"\b(?:waterproof|water resistant|splash proof|splash resistant)\b",
    "易清洁": r"(?:easy to (?:clean|wipe)|wipe clean|machine washable|dishwasher safe)",
    "折叠便携": r"\b(?:foldable|collapsible)\b|folds? (?:flat|down|up)",
    "无线连接": r"(?:bluetooth|wi fi|wireless) (?:connectivity|connection|pairing)|(?:connects?|pairs?) via (?:bluetooth|wi fi)",
    "可充电电池": r"(?:rechargeable|built in) batter(?:y|ies)|battery (?:is )?rechargeable",
    "低噪音运行": r"(?:quiet|low noise|silent) (?:(?:powerful|lift) )*(?:motor|operation|running)|(?:operates?|runs?) quietly",
}
THEMES = tuple((label, re.compile(rf"\b(?:{pattern})\b")) for label, pattern in THEME_PATTERNS.items())
FEATURE_FIELDS = re.compile(r"(?:(?:additional|special|key|product) )?features?")
ATTRIBUTE_FIELDS = re.compile(
    r"assembly instructions description|storage options|water resistance level|waterproof|shape|adjustment type|"
    r"(?:\w+ ){0,3}material(?: type)?|height adjustable|foldable|connectivity technology"
)
MISSING_VALUES = {"", "none", "no", "false", "not applicable", "n a", "unknown", "not available"}
GENERIC_FEATURES = {"adjustable", "corded", "cordless", "electric", "manual", "yes", "storage"}
NEGATION = re.compile(r"\b(?:not|no|without|lacks?|non)(?: \w+){0,2} $")
FEATURE_HEADING = re.compile(r"^\s*【([^】]+)】|^\s*([^:.!?【】\n]{4,55}):")
CLAUSE_BREAK = re.compile(r"(?<!\d)\.|\.(?!\d)|[!?;。！；\n]|,(?=\s*(?:but|however|instead)\b)", re.I)
LISTING_METADATA = {
    "asin", "brand", "brand name", "manufacturer", "model name", "model number",
    "item model number", "item type name", "customer reviews", "best sellers rank",
    "date first available", "upc", "global trade identification number",
}


@dataclass(frozen=True)
class Evidence:
    asin: str
    url: str
    source: str
    quote: str


def normalize(text):
    text = unicodedata.normalize("NFKC", text).casefold()
    return " ".join(re.findall(r"\w+", text))


def asserted_match(pattern, text):
    return any(not NEGATION.search(text[:match.start()]) for match in pattern.finditer(text))


def listing_evidence(product, *, include_other_attributes=False):
    """Yield the evidence with the phrases to classify, apart from the original quote."""
    asin, url = product["asin"], product["url"]
    for bullet in product.get("bullet_points") or ():
        if isinstance(bullet, str) and bullet.strip():
            # Match within clauses so that a negation in one clause does not affect the next.
            clauses = CLAUSE_BREAK.split(bullet)
            yield Evidence(asin, url, "五点描述", bullet), clauses, False

    for attributes in (product.get("product_details") or {}).values():
        for key, value in attributes.items():
            field = normalize(key)
            feature_list = FEATURE_FIELDS.fullmatch(field) is not None
            if not (feature_list or ATTRIBUTE_FIELDS.fullmatch(field)
                    or (include_other_attributes and field not in LISTING_METADATA)):
                continue
            normalized_value = normalize(value)
            if normalized_value in MISSING_VALUES or (
                field == "storage options" and normalized_value.startswith(("no ", "none ", "without "))
            ):
                continue
            phrases = re.split(r"[,;|、]", value) if feature_list else [f"{key} {value}"]
            yield Evidence(asin, url, "商品属性", f"{key}: {value}"), phrases, feature_list


def feature_alias(phrase):
    words = phrase.split()
    if len(words) > 1 and words[-1].endswith("ies") and len(words[-1]) > 4:
        words[-1] = words[-1][:-3] + "y"
    elif len(words) > 1 and words[-1].endswith("s") and not words[-1].endswith(("ss", "us", "is")):
        words[-1] = words[-1][:-1]
    return " ".join(words)


def remember_named_feature(groups, extra_features, original, evidence):
    phrase = normalize(original)
    if phrase in MISSING_VALUES | GENERIC_FEATURES or phrase.startswith(("not ", "no ", "non ", "without ")):
        return
    alias = feature_alias(phrase)
    label = extra_features.setdefault(alias, original.strip())
    remember(groups, label, evidence)


def remember(groups, label, evidence):
    # Repeated claims or duplicated attribute tables on one listing have one vote.
    by_asin = groups[label]
    earlier = by_asin.get(evidence.asin)
    quality = (evidence.source != "五点描述", len(evidence.quote), evidence.quote)
    if earlier is None or quality < (earlier.source != "五点描述", len(earlier.quote), earlier.quote):
        by_asin[evidence.asin] = evidence


def analyze_selling_points(products):
    groups = defaultdict(dict)
    extra_features = {}
    bullet_clauses = []
    sample = set()
    for product in products:
        for evidence, phrases, feature_list in listing_evidence(product):
            sample.add(evidence.asin)
            recognized = False
            for original in phrases:
                phrase = normalize(original)
                if not phrase:
                    continue
                matched = False
                for label, pattern in THEMES:
                    if asserted_match(pattern, phrase):
                        remember(groups, label, evidence)
                        matched = True
                        recognized = True
                if evidence.source == "五点描述":
                    bullet_clauses.append((evidence, phrase))
                if feature_list and not matched:
                    remember_named_feature(groups, extra_features, original, evidence)
            if evidence.source == "五点描述" and not recognized:
                heading = FEATURE_HEADING.match(evidence.quote)
                if heading:
                    label = heading[1] or heading[2]
                    if 2 <= len(normalize(label).split()) <= 7:
                        remember_named_feature(groups, extra_features, label, evidence)

    # An unfamiliar feature named in attributes can also be explicitly mentioned in other bullets.
    for alias, label in extra_features.items():
        if " " not in alias:
            continue
        pattern = re.compile(rf"\b{re.escape(alias)}(?:s|es)?\b")
        for evidence, phrase in bullet_clauses:
            if asserted_match(pattern, feature_alias(phrase)):
                remember(groups, label, evidence)

    ranked = sorted(groups.items(), key=lambda item: (-len(item[1]), item[0].casefold()))
    return len(sample), [(label, list(by_asin.values())) for label, by_asin in ranked]
