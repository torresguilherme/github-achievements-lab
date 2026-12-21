# Exercício de Git em um diretório temporário

Este exercício usa PowerShell 7 ou Windows PowerShell 5.1. Você vai criar
dois commits e inspecionar a diferença entre eles. O Git usa uma identidade
de exemplo configurada somente no repositório temporário.

```powershell
$lab = Join-Path ([System.IO.Path]::GetTempPath()) ([guid]::NewGuid().ToString())
git init -b main $lab
git -C $lab config user.name 'Pessoa de exemplo'
git -C $lab config user.email 'example@example.invalid'
$arquivo = Join-Path $lab 'exemplo.txt'
'primeira versão' | Set-Content -Encoding utf8 $arquivo
git -C $lab add exemplo.txt
git -C $lab commit -m 'Adiciona exemplo'
'segunda versão' | Set-Content -Encoding utf8 $arquivo
git -C $lab diff -- exemplo.txt
git -C $lab add exemplo.txt
git -C $lab commit -m 'Atualiza exemplo'
git -C $lab diff HEAD~1 HEAD -- exemplo.txt
git -C $lab status --short
```

O diff final mostra a troca de `primeira versão` por `segunda versão`. A
última chamada imprime uma saída vazia quando a árvore de trabalho está limpa.
