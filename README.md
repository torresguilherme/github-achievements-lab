# GitHub Achievements Lab

Laboratório de Git e GitHub com [um exercício reproduzível de Git](EXERCICIO-GIT.md)
e um rastreador de contribuições públicas.

## Rastreador

Instale Python 3.11 ou superior e GitHub CLI. Com uma conta autenticada
no GitHub CLI, rode:

```sh
gh auth status
python tracker.py
```

Os arquivos locais são `reports/achievements.md` e `reports/achievements.json`.
O padrão é ignorar o diretório `reports/` no Git. Use `--out` para definir outro
destino. A ferramenta usa a sessão do GitHub CLI para consultar as APIs
oficiais REST e GraphQL. A consulta complementar ao perfil público usa
HTTP sem credenciais e é a fonte da seção de selos confirmados.

- A busca identifica PRs mesclados, commits indexados, issues e PRs com
  revisão. Esses números contam unidades diferentes e não são somados.
- Estrelas são acompanhadas por repositório próprio. A estimativa de
  Starstruck usa o maior total entre os repositórios que não são forks.
- Respostas aceitas são confirmadas pelo campo `Discussion.answer` e pelo
  autor da resposta. O fórum GitHub Community é excluído da estimativa.
- Coautoria exige pelo menos duas contas vinculadas ao mesmo commit no PR,
  incluindo a conta consultada. Esta evidência pública tem cobertura parcial
  e pode divergir da elegibilidade interna do GitHub.
- A busca é paginada até o limite de 1.000 resultados, quando aplicável.
  O relatório sinaliza limites de cobertura e coleta parcial. As chamadas
  são sequenciais, com espaçamento na busca REST. A coleta encerra em caso
  de recusa da API ou de orçamento baixo.

Inclua um repositório público em que você tenha colaborado em PRs abertos
por outras pessoas:

```sh
python tracker.py --pair-repo owner/repo --pair-limit 150 --out reports
```

Use [ACHIEVEMENTS.md](ACHIEVEMENTS.md) para a checklist completa. Os dados dos
relatórios são uma fotografia do dia da coleta. Para rodar os testes:

```sh
python -m unittest -v
```
