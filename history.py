"""Track changes across public GitHub activity snapshots."""

from datetime import datetime, timezone
import json
from pathlib import Path
from tempfile import NamedTemporaryFile


METRICS = {
    "open_prs": "PRs atualmente abertos",
    "merged_prs": "PRs mesclados",
    "accepted_answers": "Respostas aceitas observadas",
    "repository_stars": "Total de estrelas dos repositórios públicos próprios",
}


def write_text(path, text):
    path.parent.mkdir(parents=True, exist_ok=True)
    with NamedTemporaryFile(
        dir=path.parent, mode="w", encoding="utf-8", newline="\n", delete=False
    ) as handle:
        temporary = Path(handle.name)
        handle.write(text)
    try:
        temporary.replace(path)
    finally:
        temporary.unlink(missing_ok=True)


def write_json(path, data):
    write_text(path, json.dumps(data, ensure_ascii=False, indent=2) + "\n")


def pull_metric(record):
    if record is None or record.get("incomplete"):
        return None
    return record["count"]


def snapshot(report):
    pulls = report["merged_prs"]
    opened = report.get("open_prs")
    answers = report["discussions"]
    repos = report["repositories"]
    return {
        "login": report["login"].lower(),
        "at": datetime.fromisoformat(report["generated_at"]).astimezone(timezone.utc).isoformat(),
        "metrics": {
            "open_prs": pull_metric(opened),
            "merged_prs": pull_metric(pulls),
            "accepted_answers": None if answers.get("truncated") else answers["count"],
            "repository_stars": sum(repo["stars"] for repo in repos),
        },
        "badges": report["profile"]["badges"],
        "progress": report["progress"],
        "open_pr_urls": sorted(opened["pulls"].values()) if opened else None,
        "merged_pr_urls": sorted(pulls["pulls"].values()),
        "accepted_answer_urls": sorted(answers["answers"]),
        "stars": {repo["name"]: repo["stars"] for repo in repos},
        "watched_discussions": report.get("watched_discussions", {}),
    }


def remember(directory, item):
    filename = item["at"].replace(":", "").replace("+0000", "Z") + ".json"
    write_json(directory / item["login"] / filename, item)


def record(directory, current, baseline=None):
    current = snapshot(current)
    account_dir = directory / current["login"]
    entries = [
        json.loads(path.read_text(encoding="utf-8")) for path in account_dir.glob("*.json")
    ]
    entries.sort(key=lambda row: row["at"])
    if not entries and baseline and baseline.get("login", "").lower() == current["login"]:
        entries.append(snapshot(baseline))
        remember(directory, entries[-1])
    if not entries or current["at"] > entries[-1]["at"]:
        remember(directory, current)
        entries.append(current)
    return entries


def compare(previous, latest):
    changes = {"metrics": {}, "new_badges": {}, "tier_changes": {},
               "new_open_prs": [], "new_merged_prs": [], "new_accepted_answers": [],
               "star_changes": {}}
    if previous is None:
        return changes
    for key in METRICS:
        before, after = previous["metrics"][key], latest["metrics"][key]
        changes["metrics"][key] = after - before if before is not None and after is not None else None
    before, after = previous["badges"], latest["badges"]
    if before is not None and after is not None:
        for slug, badge in after.items():
            if slug not in before:
                changes["new_badges"][slug] = badge
            elif before[slug]["level"] != badge["level"]:
                changes["tier_changes"][slug] = {
                    "name": badge["name"], "before": before[slug]["level"], "after": badge["level"],
                }
    for key, target in (
        ("open_pr_urls", "new_open_prs"),
        ("merged_pr_urls", "new_merged_prs"),
        ("accepted_answer_urls", "new_accepted_answers"),
    ):
        if previous[key] is not None and latest[key] is not None:
            changes[target] = sorted(set(latest[key]) - set(previous[key]))
    for repo in previous["stars"].keys() & latest["stars"].keys():
        delta = latest["stars"][repo] - previous["stars"][repo]
        if delta:
            changes["star_changes"][repo] = delta
    return changes


def evolution(entries):
    latest = entries[-1]
    previous = entries[-2] if len(entries) > 1 else None
    last_visible = next((row for row in reversed(entries[:-1]) if row["badges"] is not None), None)
    recent = compare(previous, latest)
    if last_visible is not previous:
        confirmed = compare(last_visible, latest)
        for key in ("new_badges", "tier_changes"):
            recent[key] = confirmed[key]
    return {
        "login": latest["login"], "first": entries[0]["at"], "last": latest["at"],
        "previous": previous["at"] if previous else None,
        "prior_visible_profile": last_visible["at"] if last_visible else None,
        "since_previous": recent, "since_first": compare(entries[0], latest),
        "snapshots": entries,
    }


def markdown_history(data):
    latest = data["snapshots"][-1]
    recent, overall = data["since_previous"], data["since_first"]
    lines = [
        f"# Evolução pública de @{data['login']}", "",
        f"Período em UTC: {data['first']} a {data['last']}", "",
        f"Coletas armazenadas: {len(data['snapshots'])}", "",
        "| Métrica | Atual | Desde a coleta anterior | Desde a primeira coleta |",
        "|---|---:|---:|---:|",
    ]
    for key, label in METRICS.items():
        current = latest["metrics"][key]
        deltas = [changes["metrics"].get(key) for changes in (recent, overall)]
        formatted = [f"{delta:+d}" if delta is not None else "—" for delta in deltas]
        lines.append(f"| {label} | {current if current is not None else '—'} | {' | '.join(formatted)} |")
    lines += ["", "## Alterações visíveis no perfil", ""]
    lines += [f"- {badge['name']} — {badge['level']}" for badge in recent["new_badges"].values()]
    lines += [f"- {change['name']} — {change['before']} → {change['after']}"
              for change in recent["tier_changes"].values()]
    if not recent["new_badges"] and not recent["tier_changes"]:
        lines.append("Nenhum novo selo ou mudança de nível confirmado entre as coletas comparáveis.")
    lines += ["", "## Atividade nova na coleta atual", "",
              "As listas refletem as URLs vistas no índice e podem sofrer atraso.", ""]
    for label, key in (("PR aberto", "new_open_prs"), ("PR mesclado", "new_merged_prs"),
                       ("Resposta aceita", "new_accepted_answers")):
        lines += [f"- {label} — {url}" for url in recent[key]]
    lines += [f"- [{repo}](https://github.com/{repo}) — {delta:+d} estrelas"
              for repo, delta in sorted(recent["star_changes"].items())]
    return "\n".join(lines) + "\n"
