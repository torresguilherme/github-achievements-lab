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
## Histórico e acompanhamento

O rastreador cria coletas datadas em `reports/history/` e relatórios de evolução
em `reports/evolution.md` e `reports/evolution.json`. A primeira execução importa
o relatório local anterior, caso ele pertença à mesma conta. O comparativo
inclui novos selos visíveis, mudanças de nível, PRs atualmente em aberto,
PRs mesclados, respostas aceitas e variação de estrelas por repositório.
Uma página de perfil indisponível não é tratada como ausência de selos.

Para acompanhar o aceite em tópicos conhecidos, adicione URLs públicas a
`tracked-discussions.json` e execute:

```sh
python tracker.py --watch tracked-discussions.json
```

O workflow pode ser disparado manualmente e tem uma execução semanal no
laboratório público, em runner padrão. Ele consulta só dados públicos, usa a
credencial temporária do próprio workflow e guarda as coletas em `history/`,
sem upload de artefatos. Use `--login` para escolher uma conta pública em
execuções sem uma sessão de usuário. Os comandos para execução local continuam
disponíveis quando a automação está pausada.
