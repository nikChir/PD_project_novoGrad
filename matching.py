"""Reproducible, rule-based matching for Team 12's Novograd road-report MVP.

Based on the team's HW4 rule and Nikita's exploration. No LLM, no
external service, no automatic linking. Educational synthetic city data.
"""
from __future__ import annotations

from dataclasses import dataclass
from pathlib import Path
import re
from typing import Any

import numpy as np
import pandas as pd
from sklearn.feature_extraction.text import TfidfVectorizer

ROOT = Path(__file__).resolve().parent
DATA_PATH = ROOT / "data" / "reports_dev.csv.gz"
# Exact distance conversion from the supplied data-pack README (fictional city).
LAT_METRES = 111_300.0
LON_METRES = 68_000.0

QA_PHRASES = {
    "test", "test test", "test report", "load test please ignore",
    "qa check 123", "ignore test", "testing new app", "123", "test submit",
}


@dataclass(frozen=True)
class Settings:
    radius_m: float = 50.0
    same_category_threshold: float = 0.56
    cross_category_threshold: float = 0.78
    return_window_days: int = 60
    char_weight: float = 0.65
    word_weight: float = 0.35
    max_results: int = 3


def clean_text(value: Any) -> str:
    return re.sub(r"[^a-z0-9]+", " ", str(value or "").lower()).strip()


def canonical_category(value: Any) -> str:
    return re.sub(r"\s+", " ", str(value or "").replace("&", "and").strip().lower())


def parse_date_series(col: pd.Series) -> pd.Series:
    value = col.astype("string")
    first = pd.to_datetime(value, format="%Y-%m-%d %H:%M", errors="coerce")
    second = pd.to_datetime(value, format="%d.%m.%Y %H:%M", errors="coerce")
    return first.fillna(second)


def parse_date_scalar(value: Any) -> pd.Timestamp | None:
    if value is None or pd.isna(value) or str(value).strip() == "":
        return None
    for fmt in ("%Y-%m-%d %H:%M", "%d.%m.%Y %H:%M", "%Y-%m-%dT%H:%M"):
        parsed = pd.to_datetime(str(value), format=fmt, errors="coerce")
        if pd.notna(parsed):
            return pd.Timestamp(parsed)
    return None


def valid_city_coords(lat: float, lon: float) -> bool:
    # Deliberately broad plausibility bounds for the synthetic Novograd map.
    return np.isfinite(lat) and np.isfinite(lon) and 50 <= lat <= 55 and -39 <= lon <= -34


def normalize_reports(raw: pd.DataFrame) -> pd.DataFrame:
    required = {"report_id", "created_at", "closed_at", "category", "text", "lat", "lon"}
    missing = required.difference(raw.columns)
    if missing:
        raise ValueError(f"Missing columns: {', '.join(sorted(missing))}")
    frame = raw.copy()
    frame["report_id"] = frame["report_id"].astype("string").str.strip().str.upper()
    frame = frame.loc[frame["report_id"].str.fullmatch(r"R\d{7}", na=False)]
    frame = frame.drop_duplicates(subset="report_id", keep="first").copy()
    frame["created_dt"] = parse_date_series(frame["created_at"])
    frame["closed_dt"] = parse_date_series(frame["closed_at"])
    frame = frame.loc[frame["created_dt"].notna()].copy()
    frame["lat"] = pd.to_numeric(frame["lat"], errors="coerce")
    frame["lon"] = pd.to_numeric(frame["lon"], errors="coerce")
    swapped = frame["lat"].between(-39,-34) & frame["lon"].between(50,55)
    if swapped.any():
        frame.loc[swapped, ["lat","lon"]] = frame.loc[swapped,["lon","lat"]].to_numpy()
    frame["valid_geo"] = (frame["lat"].between(50,55) & frame["lon"].between(-39,-34))
    frame["category_clean"] = frame["category"].map(canonical_category)
    frame["text_clean"] = frame["text"].fillna("").map(clean_text)
    frame["usable_text"] = frame["text_clean"].str.findall(r"[a-z]{3,}").str.len().ge(2)
    frame["bad_timeline"] = (frame["closed_dt"].notna() & (frame["closed_dt"] < frame["created_dt"]))
    frame["qa_batch"] = (
        frame["created_dt"].dt.date.eq(pd.Timestamp("2025-08-27").date())
        & frame["lat"].round(6).eq(52.392229)
        & frame["lon"].round(6).eq(-36.675190)
        & frame["text_clean"].isin(QA_PHRASES)
    )
    frame = frame.loc[~frame["qa_batch"]].copy()
    # IMPORTANT: matching array positions are now identical to DataFrame positions.
    return frame.sort_values(["created_dt","report_id"]).reset_index(drop=True)


class RoadMatcher:
    def __init__(self, path: str | Path = DATA_PATH, settings: Settings | None = None):
        self.settings = settings or Settings()
        self.data_path = Path(path)
        self.reports = normalize_reports(pd.read_csv(self.data_path))
        corpus = self.reports["text_clean"].tolist()
        self.char_vec = TfidfVectorizer(
            analyzer="char_wb", ngram_range=(3,5), min_df=2,
            sublinear_tf=True, dtype=np.float32,
        )
        self.word_vec = TfidfVectorizer(
            analyzer="word", ngram_range=(1,2), min_df=2,
            sublinear_tf=True, dtype=np.float32, token_pattern=r"(?u)\b\w+\b",
        )
        self.char_matrix = self.char_vec.fit_transform(corpus)
        self.word_matrix = self.word_vec.fit_transform(corpus)
        self.ids = self.reports.set_index("report_id", drop=False)
        self.lat = self.reports["lat"].to_numpy(dtype=float)
        self.lon = self.reports["lon"].to_numpy(dtype=float)
        self.created = self.reports["created_dt"].to_numpy(dtype="datetime64[ns]")
        self.closed = self.reports["closed_dt"].to_numpy(dtype="datetime64[ns]")
        self.good_anchor = (
            self.reports["valid_geo"] & self.reports["usable_text"]
            & ~self.reports["bad_timeline"]
        ).to_numpy(dtype=bool)
        self.categories = self.reports["category_clean"].to_numpy()
        self.report_ids = self.reports["report_id"].to_numpy()

    def example_report(self, report_id: str) -> dict:
        key = str(report_id).strip().upper()
        if key not in self.ids.index:
            raise ValueError("Report ID is not in the development archive")
        r = self.ids.loc[key]
        return {
            "report_id": str(r["report_id"]),
            "created_at": r["created_dt"].strftime("%Y-%m-%d %H:%M"),
            "text": str(r["text"]) if pd.notna(r["text"]) else "",
            "category": str(r["category"]),
            "lat": float(r["lat"]) if pd.notna(r["lat"]) else None,
            "lon": float(r["lon"]) if pd.notna(r["lon"]) else None,
        }

    def suggest(self, incoming: dict) -> dict:
        rid = str(incoming.get("report_id", "")).strip().upper()
        if not rid or len(rid) > 40 or not re.fullmatch(r"[A-Z0-9_-]+", rid):
            raise ValueError("Please provide a valid report ID (letters, digits, - or _)")
        when = parse_date_scalar(incoming.get("created_at"))
        if when is None:
            raise ValueError("Date must use YYYY-MM-DD HH:MM")
        category = canonical_category(incoming.get("category"))
        if not category:
            raise ValueError("Category is required")
        if category != "roads":
            raise ValueError("This pilot accepts Roads reports only")
        try:
            lat = float(incoming.get("lat"))
            lon = float(incoming.get("lon"))
        except (ValueError,TypeError):
            return {"status":"needs_manual_review","message":"Missing or invalid location; no automatic candidate is suggested.","report_id":rid,"candidates":[]}
        if not valid_city_coords(lat,lon):
            return {"status":"needs_manual_review","message":"Location is outside the valid Novograd data area; no match is made.","report_id":rid,"candidates":[]}
        text = clean_text(incoming.get("text"))
        if len(re.findall(r"[a-z]{3,}", text)) < 2:
            return {"status":"needs_manual_review","message":"Text is too short to match reliably; analyst review is required.","report_id":rid,"candidates":[]}

        dist = np.hypot((self.lat - lat)*LAT_METRES,(self.lon-lon)*LON_METRES)
        mask = (self.good_anchor & (dist <= self.settings.radius_m)
                & (self.created <= np.datetime64(when)) & (self.report_ids != rid))
        anchor = np.flatnonzero(mask)
        if not len(anchor):
            return {"status":"no_match","message":"No candidate passed the location and time checks. The report stays independent.","report_id":rid,"candidates":[]}

        old_closed = self.closed[anchor]
        # Old open ticket -> duplicate; old closed ticket in [0,60] days -> return.
        is_open = np.isnat(old_closed) | (old_closed > np.datetime64(when))
        delta_days = (np.datetime64(when) - old_closed)/np.timedelta64(1,"D")
        time_ok = is_open | ((delta_days >= 0) & (delta_days <= self.settings.return_window_days))
        anchor = anchor[time_ok]
        is_open = is_open[time_ok]
        if not len(anchor):
            return {"status":"no_match","message":"Nearby reports are outside the return window.","report_id":rid,"candidates":[]}

        qchar = self.char_vec.transform([text])
        qword = self.word_vec.transform([text])
        char_sims = np.asarray(self.char_matrix[anchor].multiply(qchar).sum(axis=1)).ravel()
        word_sims = np.asarray(self.word_matrix[anchor].multiply(qword).sum(axis=1)).ravel()
        sim = self.settings.char_weight*char_sims + self.settings.word_weight*word_sims
        same_cat = self.categories[anchor] == category
        threshold = np.where(same_cat,self.settings.same_category_threshold,self.settings.cross_category_threshold)
        pass_text = sim >= threshold
        anchor = anchor[pass_text]
        sim = sim[pass_text]
        is_open = is_open[pass_text]
        same_cat = same_cat[pass_text]
        if not len(anchor):
            return {"status":"no_match","message":"Nearby reports did not pass the text-similarity threshold.","report_id":rid,"candidates":[]}
        score = sim + 0.07*(1-dist[anchor]/100.0)
        # Stable tie-break, closest then newest original.
        order = np.lexsort((-self.created[anchor].astype("int64"),dist[anchor],-score))
        candidates=[]
        for ii in order[:self.settings.max_results]:
            ix=int(anchor[ii])
            row=self.reports.iloc[ix]
            kind="duplicate_candidate" if is_open[ii] else "return_candidate"
            candidates.append({
                "new_report_id":rid,
                "old_report_id":str(row["report_id"]),
                "match_type":kind,
                "distance_m":round(float(dist[ix]),1),
                "text_similarity":round(float(sim[ii]),4),
                "threshold":float(threshold[pass_text][ii]),
                "same_category":bool(same_cat[ii]),
                "old_text":str(row["text"]) if pd.notna(row["text"]) else "",
                "old_category":str(row["category"]),
                "old_created_at":row["created_dt"].strftime("%Y-%m-%d %H:%M"),
                "old_closed_at":row["closed_dt"].strftime("%Y-%m-%d %H:%M") if pd.notna(row["closed_dt"]) else None,
            })
        return {"status":"needs_approval","message":"Candidate(s) found. An analyst must approve or reject the link.","report_id":rid,"candidates":candidates}


if __name__ == "__main__":
    matcher=RoadMatcher()
    print(f"Loaded {len(matcher.reports)} development reports")
    import sys,json
    if len(sys.argv)>1:
        print(json.dumps(matcher.suggest(matcher.example_report(sys.argv[1])),indent=2,ensure_ascii=False))
