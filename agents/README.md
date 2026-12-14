# Time de agentes

Doze subagentes para o Claude Code. A regra do time: **quem cria não revisa**. O agente principal delega, um agente constrói e outros revisam e testam antes da entrega.

| Agente | Papel | Edita código? |
|---|---|---|
| `engenheiro-software` | divide a mudança por arquivo, define o contrato e confere o encaixe | não |
| `designer-software` | esboço visual aprovado antes de codar e comparação no fim | só esboços |
| `dev-front` | telas em HTML, CSS e JavaScript | sim |
| `dev-back-api` | rotas, regras de negócio e banco | sim |
| `dev-back-automacao` | fluxos, webhooks, bots e scripts | sim |
| `revisor-codigo` | defeitos reais, com arquivo e linha | não |
| `seguranca` | acesso, injeção, segredos e dados pessoais | não |
| `falha-silenciosa` | erro engolido e processo que para sem aviso | não |
| `analista-testes` | se os testes provam mesmo o conserto | não |
| `qa-funcional` | se o produto faz o que foi pedido | não |
| `qa-quebra` | o que acontece quando o usuário erra | não |
| `qa-ux` | onde o usuário trava, olhando a tela | não |

Os devs constroem e não aprovam o próprio código. Revisores só leem. Os QAs testam e não corrigem.

> **Atenção:** revisores e QAs não têm Edit nem Write, mas têm Bash para rodar testes, e pelo Bash dá para alterar arquivos. A regra de "não edita" vale por instrução, não por permissão. Confira as permissões do Claude Code (`/permissions` ou o `settings.json`) e restrinja o que o Bash pode rodar se precisar dessa garantia.

## Fluxo típico

1. `engenheiro-software` (e `designer-software`, se houver tela) planeja.
2. Os devs constroem, cada um nos seus arquivos.
3. Revisores e QAs conferem. Se alguém reprovar, volta para o dev.

## Instalar

Copie os arquivos `.md` (menos este README) para a pasta de agentes do usuário.

Linux e macOS:

```sh
mkdir -p ~/.claude/agents
cp agents/*.md ~/.claude/agents/ && rm ~/.claude/agents/README.md
```

Windows (PowerShell):

```powershell
New-Item -ItemType Directory -Force "$HOME\.claude\agents" | Out-Null
Get-ChildItem agents\*.md -Exclude README.md | Copy-Item -Destination "$HOME\.claude\agents"
```

Para usar só num projeto, copie para `.claude/agents/` dentro dele. Reinicie o Claude Code e confira com `/agents`.
