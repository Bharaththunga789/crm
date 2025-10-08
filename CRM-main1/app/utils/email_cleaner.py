# app/utils/email_cleaner.py
import re
import html
from bs4 import BeautifulSoup

# Patterns used to detect quoted-history separators
QUOTE_PATTERNS = [
    r"\nOn .+ wrote:",         # On Thu, 25 Sept 2025 wrote:
    r"\nFrom:\s",             # From: someone
    r"\nSent:\s",             # Sent: date
    r"\nTo:\s",               # To: someone
    r"\nSubject:\s",          # Subject: ...
    r"-----Original Message-----",
    r"^\s*>",                 # quoted-lines starting with >
]

# Common signature/separator markers — cut everything after these
SIGNATURE_MARKERS = [
    r"(^|\n)--\s*$",
    r"\nRegards[,|\s]",
    r"\nBest regards[,|\s]",
    r"\nSincerely[,|\s]",
    r"\nThanks[,|\s]",
    r"\nThank you[,|\s]",
]


def _html_to_text(html_body: str) -> str:
    # Use BeautifulSoup to convert HTML to plain text (keeps newlines)
    soup = BeautifulSoup(html_body, "html.parser")
    # Remove style/script blocks entirely
    for tag in soup(["style", "script"]):
        tag.decompose()
    text = soup.get_text(separator="\n")
    return text


def clean_email_body(body: str, direction: str = "inbound") -> str:
    """
    Clean an email body:
    - strip HTML
    - remove "CAUTION: External Mail" lines
    - remove quoted history but preserve short candidate replies immediately above the quote
    - remove signatures and repeated quoted markers
    - direction: "inbound" or "outbound" - inbound preserves short replies more aggressively
    """
    if not body:
        return ""

    # 1) If HTML, convert to text
    text = body
    if bool(re.search(r"<\/?[a-z][\s\S]*>", body, re.IGNORECASE)):
        try:
            text = _html_to_text(body)
        except Exception:
            text = BeautifulSoup(body, "html.parser").get_text(separator="\n")

    # 2) Decode HTML entities
    text = html.unescape(text)

    # 3) Normalize newlines and remove \r
    text = text.replace("\r", "\n")

    # 4) Remove typical caution banners and gateway footers
    text = re.sub(r"(?i)CAUTION:.*?(?:\n|$)", "", text)
    text = re.sub(r"(?i)Do not click on links or open attachments you do not trust\.+", "", text)

    # 5) Normalize multiple blank lines
    text = re.sub(r"\n{2,}", "\n\n", text).strip()

    # 6) Find earliest occurrence of any quote pattern and split there (keep part before)
    earliest_idx = None
    pattern_used = None
    for pat in QUOTE_PATTERNS:
        m = re.search(pat, text, flags=re.IGNORECASE | re.MULTILINE)
        if m:
            idx = m.start()
            if earliest_idx is None or idx < earliest_idx:
                earliest_idx = idx
                pattern_used = pat

    if earliest_idx is not None:
        preserved = text[:earliest_idx].rstrip()
    else:
        preserved = text

    # 7) Remove signature blocks after signature markers
    for sig_pat in SIGNATURE_MARKERS:
        m = re.search(sig_pat, preserved, flags=re.IGNORECASE | re.MULTILINE)
        if m:
            preserved = preserved[:m.start()].rstrip()
            break

    # 8) Remove lines that look like headers (From, Sent, To, Subject) that might still remain
    lines = preserved.splitlines()
    cleaned_lines = []
    for ln in lines:
        ln_strip = ln.strip()
        if not ln_strip:
            continue
        if re.match(r"^(From:|Sent:|To:|Subject:|Cc:)", ln_strip, flags=re.IGNORECASE):
            # stop at headers (they usually mark start of quoted block)
            break
        # drop long "-----" lines
        if re.match(r"^[-=]{2,}$", ln_strip):
            break
        cleaned_lines.append(ln_strip)

    # 9) Preserve last short reply line that might be directly above quote
    if not cleaned_lines and preserved:
        # fallback to preserving the first non-empty line
        cleaned_text = preserved.strip()
    else:
        cleaned_text = "\n".join(cleaned_lines).strip()

    # 10) Final heuristics: if inbound and cleaned_text is empty but original had a short non-empty line
    if not cleaned_text:
        # try to salvage a short standalone line before quote in the full text
        m = re.search(r"(^|\n)([^\n]{1,120})\n?(?:On .+ wrote:|From:|Sent:|To:|Subject:)", text, flags=re.IGNORECASE)
        if m:
            candidate_line = m.group(2).strip()
            if len(candidate_line.split()) <= 12:
                cleaned_text = candidate_line

    # 11) Collapse stray whitespace
    cleaned_text = re.sub(r"[ \t]{2,}", " ", cleaned_text)
    cleaned_text = re.sub(r"\n{3,}", "\n\n", cleaned_text).strip()

    return cleaned_text
