"""Replay the feed at a time cut-off and write deterministic evaluation reports."""
from __future__ import annotations

import argparse
import base64
import csv
from contextlib import closing
from dataclasses import dataclass
from datetime import datetime, timedelta, timezone
import hashlib
import html
import io
import json
import math
from pathlib import Path
import sqlite3
import subprocess
import tempfile

import numpy as np

from app.adapters.like_model import NumpyLikeModel
from app.db.feed_repository import SqliteFeedRepository
from app.services.feed_service import FeedService

DEFAULT_DB = Path("instakill.db")
DEFAULT_OUT = Path("reports")
LIMIT = 10
BOOTSTRAP_RESAMPLES = 10_000
STRATEGIES = ("chronological", "popularity", "for_you", "learned")
API_STRATEGIES = ("chronological", "for_you", "learned")
BASELINES = ("chronological", "popularity", "for_you")
USER_GROUP_ORDER = (
    "new (<10 likes)",
    "casual (10-49)",
    "regular (50-199)",
    "power (200+)",
)
CONTENT_AGE_ORDER = (
    "fresh-interest (<1 year)",
    "older-interest (>=1 year)",
)
STRATEGY_COLORS = {
    "chronological": "#4C78A8",
    "popularity": "#F58518",
    "for_you": "#54A24B",
    "learned": "#B279A2",
}
TABLES_FOR_FINGERPRINT = (
    ("user", ("id", "username", "created_at")),
    ("post", ("id", "user_id", "content", "created_at")),
    ("follow", ("follower_id", "followed_user_id", "created_at")),
    ("like", ("user_id", "post_id", "created_at")),
    ("post_topic", ("post_id", "topic")),
)


@dataclass(frozen=True)
class EvaluationRow:
    user_id: int
    strategy: str
    ndcg_at_10: float
    n_relevant: int
    user_group: str


@dataclass(frozen=True)
class MetricSummary:
    mean: float
    low: float
    high: float


@dataclass(frozen=True)
class GroupSummary:
    label: str
    user_ids: tuple[int, ...]
    strategies: dict[str, MetricSummary]
    best_baseline: str
    learned_delta: MetricSummary
    verdict: str


@dataclass(frozen=True)
class EvaluationResult:
    cutoff: datetime
    model_train_cutoff: datetime
    seed: int
    db_fingerprint: str
    git_commit: str
    rows: tuple[EvaluationRow, ...]
    activity_groups: dict[str, GroupSummary]
    content_age_groups: dict[str, GroupSummary]
    training_overlap_likes: int
    evaluation_likes: int

    @property
    def user_ids(self) -> tuple[int, ...]:
        return tuple(sorted({row.user_id for row in self.rows}))


def _utc(value: datetime) -> datetime:
    if value.tzinfo is None:
        return value.replace(tzinfo=timezone.utc)
    return value.astimezone(timezone.utc)


def _parse_timestamp(value: str) -> datetime:
    parsed = datetime.fromisoformat(value.replace("Z", "+00:00"))
    return _utc(parsed)


def _timestamp_text(value: datetime) -> str:
    return _utc(value).strftime("%Y-%m-%d %H:%M:%S")


def _iso_timestamp(value: datetime) -> str:
    return _utc(value).strftime("%Y-%m-%dT%H:%M:%SZ")


def parse_cutoff(value: str) -> datetime:
    """Parse an ISO date or datetime, treating a missing timezone as UTC."""
    try:
        parsed = datetime.fromisoformat(value.replace("Z", "+00:00"))
    except ValueError as exc:
        raise argparse.ArgumentTypeError(
            "cutoff must be an ISO date or datetime, for example 2018-01-01"
        ) from exc
    return _utc(parsed).replace(microsecond=0)


def _readonly_connection(path: Path) -> sqlite3.Connection:
    if not path.is_file():
        raise FileNotFoundError(f"database not found: {path}")
    conn = sqlite3.connect(f"{path.resolve().as_uri()}?mode=ro", uri=True)
    conn.row_factory = sqlite3.Row
    return conn


def _database_fingerprint(conn: sqlite3.Connection) -> str:
    """Hash canonical rows rather than SQLite file bytes or page layout."""
    digest = hashlib.sha256()
    for table, columns in TABLES_FOR_FINGERPRINT:
        names = ", ".join(f'"{column}"' for column in columns)
        order = ", ".join(f'"{column}"' for column in columns)
        digest.update(table.encode("utf-8") + b"\n")
        for row in conn.execute(
            f'SELECT {names} FROM "{table}" ORDER BY {order}'
        ):
            payload = json.dumps(
                list(row),
                ensure_ascii=False,
                separators=(",", ":"),
            ).encode("utf-8")
            digest.update(payload + b"\n")
    return digest.hexdigest()


def _model_training_cutoff(timestamps: list[datetime]) -> datetime:
    """Reconstruct Week 5's 70th-percentile train/validation boundary."""
    if not timestamps:
        raise ValueError("the database contains no likes")
    seconds = np.asarray([value.timestamp() for value in timestamps], dtype=np.float64)
    cutoff_seconds = int(np.quantile(seconds, 0.70))
    return datetime.fromtimestamp(cutoff_seconds, tz=timezone.utc)


def _default_cutoff(timestamps: list[datetime]) -> datetime:
    """Return one second after the event at the 80th percentile."""
    if not timestamps:
        raise ValueError("the database contains no likes")
    ordered = sorted(timestamps)
    index = math.ceil(0.80 * len(ordered)) - 1
    return ordered[index].replace(microsecond=0) + timedelta(seconds=1)


def _user_group(prior_likes: int) -> str:
    if prior_likes < 10:
        return USER_GROUP_ORDER[0]
    if prior_likes < 50:
        return USER_GROUP_ORDER[1]
    if prior_likes < 200:
        return USER_GROUP_ORDER[2]
    return USER_GROUP_ORDER[3]


def ndcg_at_10(
    ranked_post_ids: list[int] | tuple[int, ...],
    relevant_post_ids: set[int] | frozenset[int],
    k: int = LIMIT,
) -> float:
    """Compute binary-relevance NDCG@k for one ranked user feed."""
    if k <= 0 or not relevant_post_ids:
        return 0.0
    dcg = sum(
        1.0 / math.log2(position + 2)
        for position, post_id in enumerate(ranked_post_ids[:k])
        if post_id in relevant_post_ids
    )
    ideal_count = min(len(relevant_post_ids), k)
    idcg = sum(1.0 / math.log2(position + 2) for position in range(ideal_count))
    return dcg / idcg if idcg else 0.0


def build_snapshot(
    source_path: Path,
    snapshot_path: Path,
    cutoff: datetime,
) -> None:
    """Back up a database, remove post-cutoff events, and rebuild follows."""
    with closing(_readonly_connection(source_path)) as source:
        with closing(sqlite3.connect(snapshot_path)) as snapshot:
            snapshot.execute("PRAGMA foreign_keys = ON")
            source.backup(snapshot)
            cutoff_text = _timestamp_text(cutoff)
            snapshot.execute(
                """
                DELETE FROM "like"
                WHERE julianday(created_at) >= julianday(?)
                   OR post_id IN (
                       SELECT id FROM post
                       WHERE julianday(created_at) >= julianday(?)
                          OR user_id IN (
                              SELECT id FROM user
                              WHERE julianday(created_at) >= julianday(?)
                          )
                   )
                   OR user_id IN (
                       SELECT id FROM user
                       WHERE julianday(created_at) >= julianday(?)
                   )
                """,
                (cutoff_text, cutoff_text, cutoff_text, cutoff_text),
            )
            snapshot.execute(
                """
                DELETE FROM post_topic
                WHERE post_id IN (
                    SELECT id FROM post
                    WHERE julianday(created_at) >= julianday(?)
                       OR user_id IN (
                           SELECT id FROM user
                           WHERE julianday(created_at) >= julianday(?)
                       )
                )
                """,
                (cutoff_text, cutoff_text),
            )
            snapshot.execute(
                """
                DELETE FROM post
                WHERE julianday(created_at) >= julianday(?)
                   OR user_id IN (
                       SELECT id FROM user
                       WHERE julianday(created_at) >= julianday(?)
                   )
                """,
                (cutoff_text, cutoff_text),
            )
            snapshot.execute("DELETE FROM follow")
            snapshot.execute(
                "DELETE FROM user WHERE julianday(created_at) >= julianday(?)",
                (cutoff_text,),
            )
            snapshot.execute(
                """
                INSERT INTO follow (follower_id, followed_user_id, created_at)
                SELECT l.user_id, p.user_id, MIN(l.created_at)
                FROM "like" AS l
                JOIN post AS p ON p.id = l.post_id
                WHERE julianday(l.created_at) < julianday(?)
                  AND l.user_id != p.user_id
                GROUP BY l.user_id, p.user_id
                """,
                (cutoff_text,),
            )
            snapshot.commit()


def _evaluator_commit() -> str:
    root = Path(__file__).resolve().parents[1]
    result = subprocess.run(
        ["git", "log", "-1", "--format=%H", "--", "scripts/evaluate.py"],
        cwd=root,
        capture_output=True,
        check=False,
        text=True,
    )
    if result.returncode != 0:
        raise RuntimeError(f"could not read evaluator git revision: {result.stderr.strip()}")
    revision = result.stdout.strip()
    if revision:
        return revision
    head = subprocess.run(
        ["git", "rev-parse", "HEAD"],
        cwd=root,
        capture_output=True,
        check=False,
        text=True,
    )
    if head.returncode != 0 or not head.stdout.strip():
        raise RuntimeError(f"could not read repository git revision: {head.stderr.strip()}")
    return head.stdout.strip()


def _percentile_interval(values: np.ndarray) -> tuple[float, float]:
    low, high = np.percentile(values, [2.5, 97.5])
    return float(low), float(high)


def _group_summary(
    label: str,
    user_ids: tuple[int, ...],
    per_user: dict[int, dict[str, float]],
    seed: int,
) -> GroupSummary:
    matrix = np.asarray(
        [[per_user[user_id][strategy] for strategy in STRATEGIES] for user_id in user_ids],
        dtype=np.float64,
    )
    rng = np.random.default_rng(seed)
    resample_indices = rng.integers(
        0,
        len(user_ids),
        size=(BOOTSTRAP_RESAMPLES, len(user_ids)),
        dtype=np.int32,
    )
    bootstrap_means = np.empty((BOOTSTRAP_RESAMPLES, len(STRATEGIES)), dtype=np.float64)
    bootstrap_differences = np.empty(BOOTSTRAP_RESAMPLES, dtype=np.float64)

    means = matrix.mean(axis=0)
    baseline_indices = [STRATEGIES.index(name) for name in BASELINES]
    best_baseline_index = max(
        baseline_indices,
        key=lambda index: (means[index], -baseline_indices.index(index)),
    )
    learned_index = STRATEGIES.index("learned")

    chunk_size = 512
    for start in range(0, BOOTSTRAP_RESAMPLES, chunk_size):
        end = min(start + chunk_size, BOOTSTRAP_RESAMPLES)
        sampled = matrix[resample_indices[start:end]]
        bootstrap_means[start:end] = sampled.mean(axis=1)
        bootstrap_differences[start:end] = (
            sampled[:, :, learned_index] - sampled[:, :, best_baseline_index]
        ).mean(axis=1)

    strategy_summaries: dict[str, MetricSummary] = {}
    for index, strategy in enumerate(STRATEGIES):
        low, high = _percentile_interval(bootstrap_means[:, index])
        strategy_summaries[strategy] = MetricSummary(
            mean=float(means[index]),
            low=low,
            high=high,
        )

    difference = float(
        means[learned_index] - means[best_baseline_index]
    )
    low, high = _percentile_interval(bootstrap_differences)
    verdict = "wins" if low > 0 else "loses" if high < 0 else "unclear"
    return GroupSummary(
        label=label,
        user_ids=user_ids,
        strategies=strategy_summaries,
        best_baseline=STRATEGIES[best_baseline_index],
        learned_delta=MetricSummary(difference, low, high),
        verdict=verdict,
    )


def _summaries(
    per_user: dict[int, dict[str, float]],
    activity_by_user: dict[int, str],
    age_by_user: dict[int, str],
    seed: int,
) -> tuple[dict[str, GroupSummary], dict[str, GroupSummary]]:
    all_users = tuple(sorted(per_user))
    overall = _group_summary("Overall", all_users, per_user, seed)

    activity: dict[str, GroupSummary] = {"Overall": overall}
    for offset, label in enumerate(USER_GROUP_ORDER, start=1):
        user_ids = tuple(
            user_id for user_id in all_users if activity_by_user[user_id] == label
        )
        if user_ids:
            activity[label] = _group_summary(
                label, user_ids, per_user, seed + offset
            )

    content_age: dict[str, GroupSummary] = {"Overall": overall}
    for offset, label in enumerate(CONTENT_AGE_ORDER, start=10):
        user_ids = tuple(
            user_id for user_id in all_users if age_by_user[user_id] == label
        )
        if user_ids:
            content_age[label] = _group_summary(
                label, user_ids, per_user, seed + offset
            )
    return activity, content_age


def _build_evaluation_rows(
    source_path: Path,
    snapshot_path: Path,
    cutoff: datetime,
    model: NumpyLikeModel,
) -> tuple[
    tuple[EvaluationRow, ...],
    dict[int, str],
    dict[int, str],
    datetime,
    int,
    int,
    str,
]:
    with closing(_readonly_connection(source_path)) as source:
        fingerprint = _database_fingerprint(source)
        like_records = source.execute(
            'SELECT user_id, post_id, created_at FROM "like"'
        ).fetchall()
        post_records = source.execute(
            "SELECT id, user_id, created_at FROM post"
        ).fetchall()

    like_times = [_parse_timestamp(row["created_at"]) for row in like_records]
    model_train_cutoff = _model_training_cutoff(like_times)
    cutoff = _utc(cutoff)
    post_times = {
        int(row["id"]): _parse_timestamp(row["created_at"])
        for row in post_records
        if _parse_timestamp(row["created_at"]) < cutoff
    }

    prior_counts: dict[int, int] = {}
    relevant_times: dict[int, dict[int, datetime]] = {}
    for row in like_records:
        user_id = int(row["user_id"])
        post_id = int(row["post_id"])
        event_time = _parse_timestamp(row["created_at"])
        if event_time < cutoff:
            prior_counts[user_id] = prior_counts.get(user_id, 0) + 1
        elif post_id in post_times:
            relevant_times.setdefault(user_id, {})[post_id] = event_time

    user_ids = tuple(
        sorted(
            user_id
            for user_id, post_ids in relevant_times.items()
            if prior_counts.get(user_id, 0) >= 3 and post_ids
        )
    )
    if not user_ids:
        raise ValueError(
            "no evaluable users: each user needs at least 3 likes before the "
            "cut-off and at least 1 later like on a post that existed at the cut-off"
        )

    activity_by_user = {
        user_id: _user_group(prior_counts[user_id]) for user_id in user_ids
    }
    age_by_user: dict[int, str] = {}
    for user_id in user_ids:
        ages = [
            (cutoff - post_times[post_id]).total_seconds() / 86_400
            for post_id in relevant_times[user_id]
        ]
        median_age = float(np.median(ages))
        age_by_user[user_id] = (
            CONTENT_AGE_ORDER[0] if median_age < 365 else CONTENT_AGE_ORDER[1]
        )

    evaluation_likes = sum(len(relevant_times[user_id]) for user_id in user_ids)
    training_overlap_likes = sum(
        1
        for user_id in user_ids
        for event_time in relevant_times[user_id].values()
        if event_time < model_train_cutoff
    )

    def connect_snapshot() -> sqlite3.Connection:
        conn = sqlite3.connect(snapshot_path)
        conn.row_factory = sqlite3.Row
        return conn

    repository = SqliteFeedRepository(connect=connect_snapshot)
    service = FeedService(
        repository,
        clock=lambda: cutoff,
        learned_model=model,
    )
    rows: list[EvaluationRow] = []
    for user_id in user_ids:
        relevant = set(relevant_times[user_id])
        rankings: dict[str, list[int]] = {}
        for strategy in API_STRATEGIES:
            feed = service.get_feed(user_id, limit=LIMIT, strategy=strategy)
            rankings[strategy] = [item.post_id for item in feed]

        context = repository.get_feed_context(user_id, cutoff)
        if context is None:
            raise RuntimeError(
                f"evaluation user {user_id} disappeared from the snapshot"
            )
        rankings["popularity"] = [
            post.id
            for post in sorted(
                context.posts,
                key=lambda post: (
                    -context.post_like_counts.get(post.id, 0),
                    post.id if post.id is not None else -1,
                ),
            )[:LIMIT]
        ]

        for strategy in STRATEGIES:
            rows.append(
                EvaluationRow(
                    user_id=user_id,
                    strategy=strategy,
                    ndcg_at_10=ndcg_at_10(rankings[strategy], relevant),
                    n_relevant=len(relevant),
                    user_group=activity_by_user[user_id],
                )
            )

    return (
        tuple(rows),
        activity_by_user,
        age_by_user,
        model_train_cutoff,
        training_overlap_likes,
        evaluation_likes,
        fingerprint,
    )


def _write_csv(path: Path, rows: tuple[EvaluationRow, ...]) -> None:
    with path.open("w", encoding="utf-8", newline="") as file:
        writer = csv.writer(file, lineterminator="\n")
        writer.writerow(
            ("user_id", "strategy", "ndcg_at_10", "n_relevant", "user_group")
        )
        for row in sorted(
            rows,
            key=lambda item: (item.user_id, STRATEGIES.index(item.strategy)),
        ):
            writer.writerow(
                (
                    row.user_id,
                    row.strategy,
                    format(row.ndcg_at_10, ".12g"),
                    row.n_relevant,
                    row.user_group,
                )
            )


def _format_metric(summary: MetricSummary) -> str:
    return f"{summary.mean:.4f} [{summary.low:.4f}, {summary.high:.4f}]"


def _comparison_rows(
    activity: dict[str, GroupSummary],
    content_age: dict[str, GroupSummary],
) -> list[GroupSummary]:
    return [
        activity["Overall"],
        *(summary for key, summary in activity.items() if key != "Overall"),
        *(summary for key, summary in content_age.items() if key != "Overall"),
    ]


def _write_baseline_table(path: Path, result: EvaluationResult) -> None:
    overall = result.activity_groups["Overall"]
    lines = [
        "# Offline feed evaluation",
        "",
        "NDCG@10 means are over users; intervals are paired 95% user bootstrap "
        "percentile intervals (10,000 resamples).",
        "",
        "## Overall strategy scores",
        "",
        "| Strategy | Mean NDCG@10 [95% CI] | Users |",
        "|---|---:|---:|",
    ]
    for strategy in STRATEGIES:
        lines.append(
            f"| {strategy} | {_format_metric(overall.strategies[strategy])} "
            f"| {len(overall.user_ids)} |"
        )

    lines.extend(
        (
            "",
            "## Learned minus the best baseline",
            "",
            "The best baseline is selected by the highest mean in each population; "
            "the paired bootstrap compares learned against that fixed baseline.",
            "",
            "| Population slice | Best baseline | Difference [95% CI] | Users | Verdict |",
            "|---|---|---:|---:|---|",
        )
    )
    for summary in _comparison_rows(
        result.activity_groups, result.content_age_groups
    ):
        lines.append(
            f"| {summary.label} | {summary.best_baseline} | "
            f"{_format_metric(summary.learned_delta)} | {len(summary.user_ids)} "
            f"| {summary.verdict} |"
        )

    lines.extend(
        (
            "",
            "## Run metadata",
            "",
            f"- Cut-off (UTC, exclusive snapshot boundary): `{_iso_timestamp(result.cutoff)}`",
            f"- Seed: `{result.seed}`",
            f"- Evaluated users: `{len(result.user_ids)}`",
            f"- Evaluation likes: `{result.evaluation_likes}`",
            f"- Evaluation likes inside the Week 5 model-training period: "
            f"`{result.training_overlap_likes}/{result.evaluation_likes}`",
            f"- Week 5 model-training boundary (70th percentile, exclusive): "
            f"`{_iso_timestamp(result.model_train_cutoff)}`",
            f"- Database fingerprint (canonical row SHA-256): `{result.db_fingerprint}`",
            f"- Evaluator git commit: `{result.git_commit}`",
            "",
            "The Week 5 model was trained using likes before its 70th-percentile "
            "time boundary. Evaluation likes overlapping that interval are counted "
            "above; such overlap can make learned results optimistic.",
            "",
        )
    )
    path.write_text("\n".join(lines), encoding="utf-8", newline="\n")


def _html_table(result: EvaluationResult) -> str:
    overall = result.activity_groups["Overall"]
    rows = [
        "<h2>Overall strategy scores</h2>",
        "<table><thead><tr><th>Strategy</th><th>Mean NDCG@10 [95% CI]</th>"
        "<th>Users</th></tr></thead><tbody>",
    ]
    for strategy in STRATEGIES:
        metric = overall.strategies[strategy]
        rows.append(
            f"<tr><td>{html.escape(strategy)}</td><td>{_format_metric(metric)}</td>"
            f"<td>{len(overall.user_ids)}</td></tr>"
        )
    rows.extend(
        (
            "</tbody></table>",
            "<h2>Learned minus the best baseline</h2>",
            "<table><thead><tr><th>Population slice</th><th>Best baseline</th>"
            "<th>Difference [95% CI]</th><th>Users</th><th>Verdict</th>"
            "</tr></thead><tbody>",
        )
    )
    for summary in _comparison_rows(
        result.activity_groups, result.content_age_groups
    ):
        rows.append(
            f"<tr><td>{html.escape(summary.label)}</td>"
            f"<td>{html.escape(summary.best_baseline)}</td>"
            f"<td>{_format_metric(summary.learned_delta)}</td>"
            f"<td>{len(summary.user_ids)}</td>"
            f"<td>{html.escape(summary.verdict)}</td></tr>"
        )
    rows.append("</tbody></table>")
    return "".join(rows)


def _figure_png(build_figure) -> str:
    try:
        import matplotlib

        matplotlib.use("Agg")
        import matplotlib.pyplot as plt
        from matplotlib.colors import TwoSlopeNorm
    except ImportError as exc:
        raise RuntimeError(
            "dashboard generation requires the optional evaluation dependencies; "
            "install them with `pip install -e \".[eval]\"`"
        ) from exc

    figure = build_figure(plt, TwoSlopeNorm)
    buffer = io.BytesIO()
    figure.savefig(
        buffer,
        format="png",
        dpi=140,
        bbox_inches="tight",
        metadata={"Software": "InstaKill offline evaluation"},
    )
    plt.close(figure)
    return base64.b64encode(buffer.getvalue()).decode("ascii")


def _write_dashboard(path: Path, result: EvaluationResult) -> None:
    comparisons = _comparison_rows(
        result.activity_groups, result.content_age_groups
    )
    activity_summaries = [
        result.activity_groups[label]
        for label in USER_GROUP_ORDER
        if label in result.activity_groups
    ]

    def strategy_chart(plt, _two_slope_norm):
        figure, axis = plt.subplots(figsize=(8, 4.5))
        overall = result.activity_groups["Overall"]
        means = [overall.strategies[name].mean for name in STRATEGIES]
        errors = [
            (
                max(0.0, overall.strategies[name].mean - overall.strategies[name].low),
                max(0.0, overall.strategies[name].high - overall.strategies[name].mean),
            )
            for name in STRATEGIES
        ]
        axis.bar(
            np.arange(len(STRATEGIES)),
            means,
            color=[STRATEGY_COLORS[name] for name in STRATEGIES],
            bottom=0,
        )
        axis.errorbar(
            np.arange(len(STRATEGIES)),
            means,
            yerr=np.asarray(errors).T,
            fmt="none",
            ecolor="#222222",
            capsize=4,
        )
        axis.set_xticks(np.arange(len(STRATEGIES)), STRATEGIES, rotation=15)
        axis.set_ylim(0, 1.05)
        axis.set_ylabel("Mean NDCG@10 (95% user bootstrap CI)")
        axis.set_title("Which strategy ranks future likes best overall?")
        axis.grid(axis="y", alpha=0.25)
        figure.tight_layout()
        return figure

    def delta_chart(plt, two_slope_norm):
        figure, axis = plt.subplots(figsize=(9, max(4.5, 0.42 * len(comparisons))))
        labels = [summary.label for summary in comparisons]
        means = [summary.learned_delta.mean for summary in comparisons]
        bound = max(
            [abs(summary.learned_delta.low) for summary in comparisons]
            + [abs(summary.learned_delta.high) for summary in comparisons]
            + [0.01]
        )
        norm = two_slope_norm(vmin=-bound, vcenter=0, vmax=bound)
        cmap = plt.get_cmap("RdBu_r")
        colors = [cmap(norm(value)) for value in means]
        positions = np.arange(len(comparisons))
        axis.barh(positions, means, left=0, color=colors)
        errors = np.asarray(
            [
                (
                    max(0.0, summary.learned_delta.mean - summary.learned_delta.low),
                    max(0.0, summary.learned_delta.high - summary.learned_delta.mean),
                )
                for summary in comparisons
            ],
            dtype=np.float64,
        ).T
        axis.errorbar(
            means,
            positions,
            xerr=errors,
            fmt="none",
            ecolor="#222222",
            capsize=3,
        )
        axis.axvline(0, color="#222222", linewidth=1)
        axis.set_yticks(positions, labels)
        axis.set_xlabel("Learned NDCG@10 − best baseline (95% paired CI)")
        axis.set_title("Where does learned beat the best baseline?")
        axis.grid(axis="x", alpha=0.25)
        figure.tight_layout()
        return figure

    def activity_chart(plt, _two_slope_norm):
        figure, axis = plt.subplots(
            figsize=(max(8, 1.8 * len(activity_summaries)), 4.8)
        )
        positions = np.arange(len(activity_summaries))
        width = 0.18
        for index, strategy in enumerate(STRATEGIES):
            means = [
                summary.strategies[strategy].mean
                for summary in activity_summaries
            ]
            errors = np.asarray(
                [
                    (
                        max(
                            0.0,
                            summary.strategies[strategy].mean
                            - summary.strategies[strategy].low,
                        ),
                        max(
                            0.0,
                            summary.strategies[strategy].high
                            - summary.strategies[strategy].mean,
                        ),
                    )
                    for summary in activity_summaries
                ],
                dtype=np.float64,
            ).T
            x = positions + (index - (len(STRATEGIES) - 1) / 2) * width
            axis.bar(
                x,
                means,
                width,
                color=STRATEGY_COLORS[strategy],
                bottom=0,
                label=strategy,
            )
            axis.errorbar(
                x,
                means,
                yerr=errors,
                fmt="none",
                ecolor="#222222",
                capsize=2,
            )
        axis.set_xticks(
            positions, [summary.label for summary in activity_summaries], rotation=15
        )
        axis.set_ylim(0, 1.05)
        axis.set_ylabel("Mean NDCG@10 (95% user bootstrap CI)")
        axis.set_title("Which strategy works for each activity group?")
        axis.legend(frameon=False, ncol=2)
        axis.grid(axis="y", alpha=0.25)
        figure.tight_layout()
        return figure

    images = (
        (
            "strategy",
            "Which strategy ranks future likes best overall?",
            _figure_png(strategy_chart),
        ),
        (
            "difference",
            "Where does learned beat the best baseline?",
            _figure_png(delta_chart),
        ),
        (
            "activity",
            "Which strategy works for each activity group?",
            _figure_png(activity_chart),
        ),
    )
    metadata = (
        ("Cut-off (UTC)", _iso_timestamp(result.cutoff)),
        ("Seed", str(result.seed)),
        ("Evaluated users", str(len(result.user_ids))),
        (
            "Training-period evaluation likes",
            f"{result.training_overlap_likes}/{result.evaluation_likes}",
        ),
        ("Database fingerprint", result.db_fingerprint),
        ("Evaluator git commit", result.git_commit),
    )
    sections = [
        "<!doctype html><html lang=\"en\"><head><meta charset=\"utf-8\">",
        "<meta name=\"viewport\" content=\"width=device-width, initial-scale=1\">",
        "<title>InstaKill offline feed evaluation</title>",
        "<style>body{font:16px system-ui,sans-serif;max-width:1100px;margin:2rem auto;"
        "padding:0 1rem;color:#202124}table{border-collapse:collapse;width:100%;margin:1rem 0}"
        "th,td{border:1px solid #ccd0d5;padding:.55rem;text-align:left}"
        "th{background:#f3f5f7}img{max-width:100%;height:auto;border:1px solid #ddd}"
        "section{margin:2rem 0}code{overflow-wrap:anywhere}</style></head><body>",
        "<h1>InstaKill offline feed evaluation</h1>",
        "<h2>Run metadata</h2><table><tbody>",
    ]
    for label, value in metadata:
        sections.append(
            f"<tr><th>{html.escape(label)}</th><td><code>{html.escape(value)}</code></td></tr>"
        )
    sections.extend(("</tbody></table>", _html_table(result)))
    for name, title, image in images:
        sections.extend(
            (
                f"<section><h2>{html.escape(title)}</h2>",
                f"<img alt=\"{html.escape(title)}\" src=\"data:image/png;base64,{image}\">",
                "</section>",
            )
        )
    sections.append("</body></html>\n")
    path.write_text("".join(sections), encoding="utf-8", newline="\n")


def evaluate(
    db_path: Path = DEFAULT_DB,
    cutoff: datetime | None = None,
    seed: int = 42,
    out_dir: Path = DEFAULT_OUT,
) -> EvaluationResult:
    """Evaluate every eligible user, then write CSV, Markdown, and HTML reports."""
    if seed < 0:
        raise ValueError("seed must be non-negative")
    db_path = db_path.resolve()
    with closing(_readonly_connection(db_path)) as source:
        all_likes = source.execute('SELECT created_at FROM "like"').fetchall()
        timestamps = [_parse_timestamp(row["created_at"]) for row in all_likes]
        selected_cutoff = _utc(cutoff) if cutoff is not None else _default_cutoff(timestamps)
        fingerprint = _database_fingerprint(source)
    model = NumpyLikeModel.load()

    with tempfile.TemporaryDirectory(prefix="instakill-evaluation-") as directory:
        snapshot_path = Path(directory) / "snapshot.db"
        build_snapshot(db_path, snapshot_path, selected_cutoff)
        (
            rows,
            activity_by_user,
            age_by_user,
            model_train_cutoff,
            training_overlap_likes,
            evaluation_likes,
            snapshot_fingerprint,
        ) = _build_evaluation_rows(
            db_path, snapshot_path, selected_cutoff, model
        )
    if snapshot_fingerprint != fingerprint:
        raise RuntimeError("database fingerprint changed during evaluation")

    per_user: dict[int, dict[str, float]] = {}
    for row in rows:
        per_user.setdefault(row.user_id, {})[row.strategy] = row.ndcg_at_10
    activity_groups, content_age_groups = _summaries(
        per_user, activity_by_user, age_by_user, seed
    )
    result = EvaluationResult(
        cutoff=selected_cutoff,
        model_train_cutoff=model_train_cutoff,
        seed=seed,
        db_fingerprint=fingerprint,
        git_commit=_evaluator_commit(),
        rows=rows,
        activity_groups=activity_groups,
        content_age_groups=content_age_groups,
        training_overlap_likes=training_overlap_likes,
        evaluation_likes=evaluation_likes,
    )

    out_dir.mkdir(parents=True, exist_ok=True)
    _write_csv(out_dir / "eval_results.csv", result.rows)
    _write_baseline_table(out_dir / "baseline_table.md", result)
    _write_dashboard(out_dir / "dashboard.html", result)
    return result


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--db", type=Path, default=DEFAULT_DB)
    parser.add_argument("--cutoff", type=parse_cutoff, default=None)
    parser.add_argument("--seed", type=int, default=42)
    parser.add_argument("--out", type=Path, default=DEFAULT_OUT)
    args = parser.parse_args()
    result = evaluate(args.db, args.cutoff, args.seed, args.out)
    print(
        f"Evaluated {len(result.user_ids)} users at {_iso_timestamp(result.cutoff)}; "
        f"wrote reports to {args.out}."
    )
    print(
        f"Learned minus best baseline: "
        f"{_format_metric(result.activity_groups['Overall'].learned_delta)} "
        f"({result.activity_groups['Overall'].verdict})."
    )


if __name__ == "__main__":
    main()
