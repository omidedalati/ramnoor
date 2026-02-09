from __future__ import annotations

import pandas as pd

from admin.__init__ import _normalize_search_text, _SEARCH_TRANSLATION


def test_admin_search_normalizes_persian_arabic_and_dashes() -> None:
    row_val = "قطعات آلومینومی – اکسترود پروفیل عرض ۳ سانت"
    user_query = "قطعات آلومینومی - اکسترود پروفیل عرض 3 سانت"

    q_norm = _normalize_search_text(user_query)
    v_norm = _normalize_search_text(row_val)

    assert q_norm
    assert q_norm in v_norm

    # ensure pandas-side normalization stays compatible
    df = pd.DataFrame({"name": [row_val]})
    hits = (
        df["name"]
        .astype(str)
        .str.lower()
        .str.translate(_SEARCH_TRANSLATION)
        .str.replace(r"[^0-9a-z\u0600-\u06FF]+", "", regex=True)
        .str.contains(q_norm, na=False, regex=False)
    )
    assert bool(hits.iloc[0]) is True

