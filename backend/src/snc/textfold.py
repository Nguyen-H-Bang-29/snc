"""ASCII fold for Vietnamese text as banks print it.

Used for the SPEC §4 *VietQR* memo and ``BankAccount.account_name``. NFD, drop combining marks
(Unicode category Mn), ``đ/Đ`` → ``d/D`` (U+0111/U+0110 are base letters with no decomposition,
so NFD alone leaves them), upper-case, every run of non-``[A-Z0-9]`` → one space,
trimmed. "Nguyễn Thị Ánh Đào" → "NGUYEN THI ANH DAO".
"""

from __future__ import annotations

import re
import unicodedata
from typing import Final

_D_MAP: Final = str.maketrans({"đ": "d", "Đ": "D"})
_NON_ALNUM: Final = re.compile(r"[^A-Z0-9]+")


def ascii_upper(text: str) -> str:
    decomposed = unicodedata.normalize("NFD", text.translate(_D_MAP))
    bare = "".join(ch for ch in decomposed if unicodedata.category(ch) != "Mn")
    return _NON_ALNUM.sub(" ", bare.upper()).strip()
