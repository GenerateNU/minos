"""Score math and time per part, from spec 02. Pure functions, no database."""

from collections.abc import Iterable, Mapping
from dataclasses import dataclass
from datetime import datetime

from app.template import Criterion, Template


@dataclass(frozen=True)
class Score:
    """A criterion's level (None until picked) and evidence."""

    level: int | None
    evidence: str


@dataclass(frozen=True)
class Totals:
    """What the scorecard shows next to the total."""

    total: int
    max: int
    scored: int
    criteria: int
    needs_discussion: bool


@dataclass(frozen=True)
class Missing:
    """What still blocks submit in one part. section_id None is wrap up."""

    section_id: str | None
    items: list[str]


def totals(template: Template, scores: Mapping[str, Score], flags: int) -> Totals:
    """Add up the levels picked.

    Args:
        template: The session's template snapshot.
        scores: Scores by criterion id.
        flags: How many red flags are raised.

    Returns:
        The total, the maximum (criteria times the top of the scale), how many
        criteria have a level, and whether the session needs discussion.
    """
    levels = [s.level for s in scores.values() if s.level is not None]
    top = max(level.value for level in template.scale)
    return Totals(
        total=sum(levels),
        max=len(template.criteria) * top,
        scored=len(levels),
        criteria=len(template.criteria),
        needs_discussion=flags > 0,
    )


def missing(
    template: Template, scores: Mapping[str, Score], strengths: str
) -> list[Missing]:
    """List what blocks submit, by part, in interview order. Ids only.

    Every criterion needs a level and non-blank evidence, and strengths can't
    be blank. Overall criteria and strengths belong to wrap up.

    Args:
        template: The session's template snapshot.
        scores: Scores by criterion id.
        strengths: What they do well.

    Returns:
        One entry per part with something missing, wrap up last.
    """

    def needs(criteria: Iterable[Criterion]) -> list[str]:
        items = []
        for c in criteria:
            score = scores.get(c.id)
            if score is None or score.level is None:
                items.append(f"{c.id}.level")
            if score is None or not score.evidence.strip():
                items.append(f"{c.id}.evidence")
        return items

    groups = [
        Missing(s.id, needs(c for c in template.criteria if c.scope == s.id))
        for s in template.sections
    ]
    wrap_up = needs(c for c in template.criteria if c.scope == "overall")
    if not strengths.strip():
        wrap_up.append("strengths")
    groups.append(Missing(None, wrap_up))
    return [g for g in groups if g.items]


def seconds_per_part(
    template: Template,
    events: Iterable[tuple[str, str | None, datetime]],
    now: datetime,
) -> dict[str, int]:
    """Add up time per part from part_started and part_ended events.

    Args:
        template: The session's template snapshot.
        events: (type, section_id, time) for each event, oldest first.
        now: The current time, to count a part that is still open.

    Returns:
        Whole seconds per section id, for every section.
    """
    spent = {s.id: 0.0 for s in template.sections}
    open_part: tuple[str, datetime] | None = None
    for kind, section_id, at in events:
        if kind == "part_started" and section_id is not None:
            open_part = (section_id, at)
        elif kind == "part_ended" and open_part is not None:
            spent[open_part[0]] += (at - open_part[1]).total_seconds()
            open_part = None
    if open_part is not None:
        spent[open_part[0]] += (now - open_part[1]).total_seconds()
    return {section_id: int(total) for section_id, total in spent.items()}
