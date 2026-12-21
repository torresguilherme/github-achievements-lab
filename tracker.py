"""Relatório de contribuições públicas no GitHub, usando a sessão do gh."""

import argparse
from datetime import datetime, timezone
from html.parser import HTMLParser
import json
import os
from pathlib import Path
import re
import subprocess
import sys
import time
from urllib.parse import parse_qs, urlencode, urlsplit
from urllib.request import Request, urlopen

from history import evolution, markdown_history, record, write_json, write_text


TIERS = {
    "pull-shark": ("Pull Shark", (2, 16, 128, 1024)),
    "pair-extraordinaire": ("Pair Extraordinaire", (1, 10, 24, 48)),
    "galaxy-brain": ("Galaxy Brain", (2, 8, 16, 32)),
    "starstruck": ("Starstruck", (16, 128, 512, 4096)),
    "finishing-touch": ("Finishing Touch", (1, 4, 16, 32)),
}
LEVELS = ("Inicial", "Bronze", "Prata", "Ouro")
PROFILE_LEVELS = {"bronze": "Bronze", "silver": "Prata", "gold": "Ouro"}
RESERVE = 2
SEARCH_LIMIT = 1000


class CollectionError(Exception):
    pass


class GitHub:
    def __init__(self):
        self.resources = self.request("rate_limit")["resources"]
        self.last_request = 0.0
        self.last_search = 0.0

    def request(self, endpoint, parameters=None, *, payload=None):
        path = endpoint
        if parameters:
            path += "?" + urlencode(parameters)
        args = ["gh", "api", "--hostname", "github.com", path]
        if payload is not None:
            args.extend(["--method", "POST", "--input", "-"])
        try:
            result = subprocess.run(
                args,
                input=json.dumps(payload) if payload is not None else None,
                capture_output=True,
                encoding="utf-8",
                errors="replace",
                timeout=35,
                check=False,
                env={key: value for key, value in os.environ.items() if key != "GH_DEBUG"},
            )
        except (OSError, subprocess.TimeoutExpired) as exc:
            raise CollectionError("Falha ao iniciar o gh ou tempo de consulta excedido.") from exc
        if result.returncode:
            # Evita incluir respostas brutas, variáveis de ambiente ou saída do gh.
            raise CollectionError(
                f"Consulta recusada em {endpoint.split('/')[0]}. "
                "Confira gh auth status e os limites da API antes de tentar novamente."
            )
        return json.loads(result.stdout)

    def reserve(self, resource):
        state = self.resources[resource]
        if state["reset"] <= time.time():
            self.resources = self.request("rate_limit")["resources"]
            state = self.resources[resource]
        if state["remaining"] <= RESERVE:
            reset = datetime.fromtimestamp(state["reset"], timezone.utc).isoformat()
            raise CollectionError(f"Orçamento de {resource} atingido. Reinício em {reset}.")
        wait_until = self.last_request + 0.2
        if resource == "search":
            wait_until = max(wait_until, self.last_search + 2.1)
        time.sleep(max(0.0, wait_until - time.monotonic()))
        self.last_request = time.monotonic()
        if resource == "search":
            self.last_search = self.last_request
        state["remaining"] -= 1

    def rest(self, endpoint, **parameters):
        self.reserve("search" if endpoint.startswith("search/") else "core")
        return self.request(endpoint, parameters)

    def graphql(self, query, **variables):
        self.reserve("graphql")
        response = self.request(
            "graphql",
            payload={
                "query": "query " + query,
                "variables": variables,
            },
        )
        if response.get("errors"):
            raise CollectionError("O GitHub retornou erros na consulta GraphQL.")
        data = response["data"]
        rate = data.pop("rateLimit", None)
        if rate is not None:
            self.resources["graphql"] = {
                "remaining": rate["remaining"],
                "reset": datetime.fromisoformat(rate["resetAt"]).timestamp(),
            }
        return data


class AchievementCards(HTMLParser):
    def __init__(self, login):
        super().__init__()
        self.login = login
        self.slug = None
        self.profile_page = False
        self.badges = {}

    def handle_starttag(self, tag, attrs):
        attrs = dict(attrs)
        if tag == "meta" and attrs.get("name") == "route-controller":
            self.profile_page = attrs.get("content") == "profiles_achievements"
        if tag == "a":
            url = urlsplit(attrs.get("href", ""))
            self.slug = None
            values = parse_qs(url.query).get("achievement", [])
            if url.path.lower() == f"/{self.login.lower()}" and values:
                if re.fullmatch(r"[a-z0-9-]+", values[0]):
                    self.slug = values[0]
        if self.slug is not None and tag == "img":
            alt = attrs.get("alt", "")
            if alt.startswith("Achievement: ") and attrs.get("data-hovercard-type") == "achievement":
                self.badges.setdefault(self.slug, {"name": alt.removeprefix("Achievement: "), "level": "Inicial"})
        if self.slug in self.badges and tag == "span":
            for raw, level in PROFILE_LEVELS.items():
                if f"achievement-tier-label--{raw}" in attrs.get("class", "").split():
                    self.badges[self.slug]["level"] = level

    def handle_endtag(self, tag):
        if tag == "a":
            self.slug = None


def public_badges(login):
    url = f"https://github.com/{login}?tab=achievements"
    try:
        # A página pública é consultada separadamente, sem a autenticação do gh.
        with urlopen(Request(url, headers={"User-Agent": "github-achievements-lab"}), timeout=12) as response:
            html = response.read().decode("utf-8", errors="replace")
    except OSError:
        return {"url": url, "badges": None}
    parser = AchievementCards(login)
    parser.feed(html)
    return {"url": url, "badges": parser.badges if parser.profile_page else None}


def owned_repos(api, login):
    repos = []
    for page in range(1, 501):
        batch = api.rest(f"users/{login}/repos", type="owner", per_page=100, page=page)
        repos.extend(
            {"name": repo["full_name"], "url": repo["html_url"], "stars": repo["stargazers_count"],
             "fork": repo["fork"], "archived": repo["archived"]}
            for repo in batch if not repo["private"]
        )
        if len(batch) < 100:
            return sorted(repos, key=lambda repo: (-repo["stars"], repo["name"].lower()))
    raise CollectionError("A listagem de repositórios excedeu o limite local.")


def list_prs(api, query, max_pages=10):
    urls = {}
    incomplete = False
    for page in range(1, max_pages + 1):
        result = api.rest("search/issues", q=query, per_page=100, page=page,
                          sort="created", order="asc")
        incomplete |= result["incomplete_results"]
        for item in result["items"]:
            urls[item["node_id"]] = item["html_url"]
        if len(result["items"]) < 100 or 100 * page >= result["total_count"]:
            break
    return {
        "count": result["total_count"],
        "incomplete": incomplete,
        "truncated": result["total_count"] > len(urls),
        "pulls": urls,
    }


def public_activity(api, login):
    queries = {
        "commits_indexados": ("commits", f"author:{login} is:public"),
        "issues_abertas_pelo_usuario": ("issues", f"author:{login} is:issue is:public"),
        "prs_abertos_pelo_usuario": ("issues", f"author:{login} is:pr is:public"),
        "prs_com_revisao_do_usuario": ("issues", f"reviewed-by:{login} is:pr is:public"),
    }
    stats = {}
    for label, (kind, query) in queries.items():
        result = api.rest(f"search/{kind}", q=query, per_page=1)
        stats[label] = {"count": result["total_count"], "incomplete": result["incomplete_results"]}
    return stats


def accepted_answers(api, login):
    query = """
    ($q: String!, $cursor: String) {
      rateLimit { remaining resetAt }
      search(type: DISCUSSION, query: $q, first: 50, after: $cursor) {
        discussionCount
        pageInfo { hasNextPage endCursor }
        nodes {
          ... on Discussion {
            repository { nameWithOwner isPrivate }
            answer { url author { login } }
          }
        }
      }
    }
    """
    answers = set()
    excluded = set()
    searches = {}
    for qualifier in ("answered-by", "commenter"):
        cursor = None
        search = f"{qualifier}:{login} is:answered is:public"
        for _ in range(SEARCH_LIMIT // 50):
            page = api.graphql(query, q=search, cursor=cursor)["search"]
            for node in page["nodes"]:
                if not node or (node.get("repository") or {}).get("isPrivate", True):
                    continue
                answer = node.get("answer") or {}
                author = answer.get("author") or {}
                if author.get("login", "").lower() != login.lower():
                    continue
                if node["repository"]["nameWithOwner"].lower() == "github/community":
                    excluded.add(answer["url"])
                else:
                    answers.add(answer["url"])
            if not page["pageInfo"]["hasNextPage"]:
                break
            cursor = page["pageInfo"]["endCursor"]
        searches[qualifier] = page["discussionCount"]
    return {"count": len(answers), "answers": sorted(answers), "excluded": sorted(excluded),
            "search_counts": searches, "truncated": any(n >= SEARCH_LIMIT for n in searches.values())}


def watched_discussions(api, login, urls):
    query = """
    ($owner: String!, $name: String!, $number: Int!) {
      rateLimit { remaining resetAt }
      repository(owner: $owner, name: $name) {
        isPrivate
        discussion(number: $number) {
          closed locked
          answer { url author { login } }
        }
      }
    }
    """
    results = {}
    for url in urls:
        parts = urlsplit(url)
        match = re.fullmatch(r"/([A-Za-z0-9_.-]+)/([A-Za-z0-9_.-]+)/discussions/([1-9][0-9]*)", parts.path)
        if parts.netloc != "github.com" or parts.scheme != "https" or not match or parts.query:
            raise CollectionError("Use URLs p?blicas GitHub no formato owner/repo/discussions/123.")
        owner, name, number = match.groups()
        base = f"https://github.com/{owner}/{name}/discussions/{number}"
        if base in results:
            continue
        data = api.graphql(query, owner=owner, name=name, number=int(number))["repository"]
        discussion = data["discussion"] if data and not data["isPrivate"] else None
        if discussion is None:
            results[base] = {"status":"unavailable", "answer":None}
            continue
        answer = discussion["answer"]
        status = "closed" if discussion["closed"] or discussion["locked"] else "awaiting"
        if answer:
            author = (answer["author"] or {}).get("login", "")
            if f"{owner}/{name}".lower() == "github/community":
                status = "excluded"
            else:
                status = "accepted" if author.lower() == login.lower() else "answered_elsewhere"
        results[base] = {"status": status, "answer": answer["url"] if answer else None}
    return results


def coauthored_prs(api, login, candidates, limit):
    query = """
    ($id: ID!, $cursor: String) {
      rateLimit { remaining resetAt }
      node(id: $id) {
        ... on PullRequest {
          merged
          repository { isPrivate }
          commits(first: 50, after: $cursor) {
            pageInfo { hasNextPage endCursor }
            nodes {
              commit {
                authors(first: 25) { pageInfo { hasNextPage } nodes { user { login } } }
              }
            }
          }
        }
      }
    }
    """
    matched = []
    partial = False
    inspected = 0
    for pull_id, url in list(candidates.items())[:limit]:
        cursor = None
        inspected += 1
        for _ in range(20):
            pull = api.graphql(query, id=pull_id, cursor=cursor)["node"]
            if not pull or not pull.get("merged") or pull["repository"]["isPrivate"]:
                partial = True
                break
            commits = pull["commits"]
            found = False
            for node in commits["nodes"]:
                authors = node["commit"]["authors"]
                people = {author["user"]["login"].lower() for author in authors["nodes"]
                          if author and author["user"]}
                partial |= authors["pageInfo"]["hasNextPage"]
                if login.lower() in people and len(people) > 1:
                    found = True
                    break
            if found:
                matched.append(url)
                break
            if not commits["pageInfo"]["hasNextPage"]:
                break
            cursor = commits["pageInfo"]["endCursor"]
        else:
            partial = True
    return {"count": len(matched), "pulls": matched, "inspected": inspected,
            "candidates": len(candidates), "truncated": partial or inspected < len(candidates)}


def progress(slug, count, visible):
    name, thresholds = TIERS[slug]
    confirmed = (visible or {}).get(slug, {}).get("level")
    levels = [
        {"level": level, "threshold": threshold,
         "missing_estimate": None if count is None else max(0, threshold - count)}
        for level, threshold in zip(LEVELS, thresholds)
    ]
    reached = [item["level"] for item in levels if item["missing_estimate"] == 0]
    current = confirmed or (reached[-1] if reached else None)
    next_index = LEVELS.index(current) + 1 if current else 0
    return {
        "name": name, "confirmed_visible": confirmed, "estimated": reached[-1] if reached else None,
        "observed_count": count, "next_level": levels[next_index] if next_index < len(levels) else None,
        "levels": levels,
    }


def collect(api, pair_repos, pair_limit, login=None, watch=()):
    login = login or api.rest("user")["login"]
    if not re.fullmatch(r"[A-Za-z0-9-]+", login):
        raise CollectionError("Login fora do formato esperado.")
    repos = owned_repos(api, login)
    pulls = list_prs(api, f"author:{login} is:pr is:merged is:public")
    opened = list_prs(api, f"author:{login} is:pr is:open is:public")
    activity = public_activity(api, login)
    answers = accepted_answers(api, login)
    watched = watched_discussions(api, login, watch)
    for result in watched.values():
        if result["status"] == "accepted" and result["answer"]:
            answers["answers"].append(result["answer"])
    answers["answers"] = sorted(set(answers["answers"]))
    answers["count"] = len(answers["answers"])
    pair_candidates = dict(pulls["pulls"])
    pair_search_cut = pulls["truncated"] or pulls["incomplete"]
    for repo in pair_repos:
        if not re.fullmatch(r"[A-Za-z0-9_.-]+/[A-Za-z0-9_.-]+", repo):
            raise CollectionError("Use --pair-repo no formato owner/repo.")
        extra = list_prs(api, f"repo:{repo} is:pr is:merged is:public")
        pair_candidates.update(extra["pulls"])
        pair_search_cut |= extra["truncated"] or extra["incomplete"]
    pairs = coauthored_prs(api, login, pair_candidates, pair_limit)
    pairs["truncated"] |= pair_search_cut
    pairs["additional_repos"] = pair_repos
    badges = public_badges(login)
    counts = {
        "pull-shark": pulls["count"],
        "pair-extraordinaire": pairs["count"],
        "galaxy-brain": answers["count"],
        "starstruck": max((repo["stars"] for repo in repos if not repo["fork"]), default=0),
        "finishing-touch": None,
    }
    return {
        "login": login, "generated_at": datetime.now(timezone.utc).isoformat(),
        "profile": badges, "activity": activity, "merged_prs": pulls, "coauthored_prs": pairs,
        "discussions": answers, "repositories": repos,
        "open_prs": opened, "watched_discussions": watched,
        "progress": {slug: progress(slug, count, badges["badges"]) for slug, count in counts.items()},
    }


def markdown(report):
    profile = report["profile"]
    visible = profile["badges"]
    lines = [
        f"# Achievements públicos de @{report['login']}", "", f"UTC: {report['generated_at']}", "",
        f"[Perfil público no GitHub]({profile['url']})", "", "## Selos exibidos pelo GitHub", "",
    ]
    if visible is None:
        lines.append("Página pública indisponível ou estrutura não reconhecida.")
    elif not visible:
        lines.append("Nenhum selo visível na página pública consultada.")
    else:
        for slug, badge in visible.items():
            lines.append(f"- [{badge['name']}]({profile['url']}&achievement={slug}) — {badge['level']}")
    lines.extend([
        "", "## Estimativas a partir da atividade pública", "",
        "| Conquista | Contagem observada | Nível apenas estimado | Próximo marco | Faltam (estimativa) |",
        "|---|---:|---|---|---:|",
    ])
    for item in report["progress"].values():
        nxt = item["next_level"] or {}
        lines.append(
            f"| {item['name']} | {item['observed_count'] if item['observed_count'] is not None else '—'}"
            f" | {item['estimated'] or '—'} | {nxt.get('level', '—')}"
            f" | {nxt['missing_estimate'] if nxt.get('missing_estimate') is not None else '—'} |"
        )
    lines += ["", "## Atividade e cobertura", ""]
    for name, stat in report["activity"].items():
        lines.append(f"- {name.replace('_', ' ')} — {stat['count']}" + (" (parcial)" if stat["incomplete"] else ""))
    pairs = report["coauthored_prs"]
    pulls = report["merged_prs"]
    opened = report["open_prs"]
    answers = report["discussions"]
    lines += [
        f"- PRs em aberto ? {len(opened['pulls'])} URLs listadas de {opened['count']} resultados do ?ndice.",
        f"- PRs mesclados — {len(pulls['pulls'])} URLs listadas de {pulls['count']} resultados do índice.",
        f"- Coautoria — {pairs['inspected']} de {pairs['candidates']} PRs candidatos inspecionados.",
        f"- Discussions — {answers['count']} respostas confirmadas na API e elegibilidade estimada.",
    ]
    if any(item["truncated"] for item in (opened, pulls, pairs, answers)) or opened["incomplete"] or pulls["incomplete"]:
        lines.append("- Pelo menos uma coleta foi parcial. Consulte os indicadores no JSON.")
    lines += [
        "- As contagens vêm de índices públicos e podem divergir do histórico interno do GitHub.",
        "- Pair Extraordinaire cobre os PRs do usuário e de repositórios indicados por --pair-repo.",
        "- Repositórios github/community ficam fora da estimativa de Galaxy Brain.", "",
        "## Repositórios públicos próprios", "",
    ]
    for repo in report["repositories"]:
        lines.append(f"- [{repo['name']}]({repo['url']}) — {repo['stars']} estrelas" + (" (fork)" if repo["fork"] else ""))
    lines += ["", "## Evidências de atividade pública", ""]
    for title, urls in (
        ("PRs em aberto", opened["pulls"].values()),
        ("PRs mesclados", pulls["pulls"].values()),
        ("PRs com coautoria observada", pairs["pulls"]),
        ("Respostas aceitas", answers["answers"]),
    ):
        lines.extend([f"### {title}", ""])
        lines.extend(f"- {url}" for url in urls)
        if not urls:
            lines.append("Nenhum resultado nos dados coletados.")
        lines.append("")
    if report["watched_discussions"]:
        lines += ["### Discussions acompanhadas", ""]
        labels = {"awaiting": "aguardando aceite", "closed": "fechada ou bloqueada",
                  "accepted": "resposta aceita", "answered_elsewhere": "resposta de outra conta aceita",
                  "unavailable": "indispon?vel", "excluded": "fora da estimativa"}
        for url, result in report["watched_discussions"].items():
            lines.append(f"- [{labels[result['status']]}]({result['answer'] or url})")
        lines.append("")
    return "\n".join(lines)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--out", type=Path, default=Path("reports"), help="Diretório local de saída")
    parser.add_argument("--pair-repo", action="append", default=[], help="Repositório público adicional para coautoria")
    parser.add_argument("--pair-limit", type=int, default=150, help="Máximo de PRs inspecionados na busca por coautoria")
    parser.add_argument("--login", help="Conta p?blica consultada (padr?o: usu?rio autenticado)")
    parser.add_argument("--history", type=Path, help="Diret?rio das coletas (padr?o: <out>/history)")
    parser.add_argument("--watch", type=Path, help="JSON com URLs p?blicas de Discussions a acompanhar")
    args = parser.parse_args()
    if not 0 <= args.pair_limit <= 1000:
        parser.error("--pair-limit deve estar entre 0 e 1000")
    try:
        watch = json.loads(args.watch.read_text(encoding="utf-8")) if args.watch else []
        if not isinstance(watch, list) or not all(isinstance(url, str) for url in watch):
            raise CollectionError("--watch exige uma lista JSON de URLs p?blicas.")
        json_path = args.out / "achievements.json"
        baseline = json.loads(json_path.read_text(encoding="utf-8")) if json_path.is_file() else None
        report = collect(GitHub(), args.pair_repo, args.pair_limit, login=args.login, watch=watch)
        changes = evolution(record(args.history or args.out / "history", report, baseline))
        write_json(json_path, report)
        write_text(args.out / "achievements.md", markdown(report))
        write_json(args.out / "evolution.json", changes)
        write_text(args.out / "evolution.md", markdown_history(changes))
    except CollectionError as exc:
        print(f"Coleta interrompida. {exc}", file=sys.stderr)
        return 1
    except (OSError, ValueError, KeyError):
        print("Falha ao processar a resposta da API ou gravar os relatórios.", file=sys.stderr)
        return 1
    print(f"Relatórios gravados em {args.out.resolve()}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
