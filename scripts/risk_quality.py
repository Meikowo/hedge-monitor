"""Conservative, shared gates. Unknown facts stay unknown, never inferred."""
from __future__ import annotations

import re


def compact(text: str) -> str:
    return re.sub(r'\s+', '', str(text or ''))


def explicit_stock_codes(text: str) -> set[str]:
    # Six-digit amounts and unrelated document numbers are not stock identifiers.
    patterns = (
        r'(?:股票代码|证券代码|股票简称及代码)[:：]?\s*([0368]\d{5})(?!\d)',
        r'(?<!\d)([0368]\d{5})\.(?:SZ|SH|BJ)\b',
        r'\b(?:SZ|SH|BJ)([0368]\d{5})(?!\d)',
    )
    return {code for pattern in patterns for code in re.findall(pattern, text, re.I)}


def company_name_present(name: str, text: str) -> bool:
    if not name or len(name) < 4:
        return False
    for match in re.finditer(re.escape(name), text):
        # E.g. 北方国际航运核心区 is a place, not 北方国际 the issuer.
        suffix = text[match.end():match.end() + 16]
        if re.match(r'(?:航运|物流|贸易|金融)?(?:核心区|中心|园区|开发区|合作区|航运核心区)', suffix):
            continue
        return True
    return False


def has_concrete_adverse_fact(text: str) -> bool:
    text = compact(text)
    # Must be an observed adverse event, not just a generic risk list.
    return bool(re.search(
        r'(?:被|遭|发生|出现|导致|已|因).{0,20}(?:强制平仓|强平|爆仓|保证金不足|流动性危机)'
        r'|(?:未经授权|超授权).{0,16}(?:开展|进行|交易)'
        r'|(?:收到|被|遭|出具|下发).{0,16}(?:问询函|监管函|行政处罚|纪律处分|责令整改)', text))


def offset_only_loss(text: str) -> bool:
    """Hold ambiguous offset claims for review; independent adverse facts survive."""
    text = compact(text)
    offset = bool(re.search(
        r'(?:抵补|对冲|抵消|综合|净).{0,16}(?:盈利|收益)(?:为|约|合计|仅)?[+]?\d'
        r'|(?:被套期|对应).{0,35}(?:反向汇兑收益|反向收益)'
        r'|套保效果显著|有效对冲风险|纸面波动', text))
    # A disclosed material loss or separate forced liquidation is still in scope.
    material = bool(re.search(r'(?:亏损|损失).{0,25}(?:占.{0,10}净利润|达到.{0,15}披露标准)', text))
    return offset and not material and not has_concrete_adverse_fact(text)


def same_event_text(left: str, right: str) -> bool:
    """Only identical substantive excerpts deduplicate automatically.

    Similar dates, the same company or matching amounts alone are not identity.
    Different wording remains separate until a verified relation is available.
    """
    def normalize(value):
        value = re.sub(r'^据[^：:]{1,30}报道[：:]', '', str(value or ''))
        return re.sub(r'[\s。；;！!，,]+', '', value)
    a, b = normalize(left), normalize(right)
    return len(a) >= 16 and a == b
