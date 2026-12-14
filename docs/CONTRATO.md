# Contrato interno do Argos

O Argos é um assistente de voz e olho para o Claude Code no Windows.

- A **voz** lê em voz alta a resposta do agente quando ele termina.
- O **olho** é uma janelinha hexagonal, sempre por cima das outras, que mostra o estado do agente.

## Peças

| Peça | Arquivo | Quem escreve |
|---|---|---|
| Gancho e motor de voz | `argos/voz.py` | back |
| Janela do olho | `argos/olho.py` | front |
| Desenho do olho (Pillow, sem janela) | `argos/desenho.py` | front |
| Instalador dos ganchos | `instalar.py` | back |
| Configuração de exemplo | `argos/config.exemplo.json` | back |

## Pasta de estado

Fica em `%TEMP%\argos\`. Cada usuário do Windows tem a sua.

| Arquivo | Quem grava | Quem lê | Formato |
|---|---|---|---|
| `estado.json` | voz (sempre gravação atômica: tmp + `os.replace`) | olho | `{"modo": "dormindo" \| "trabalhando" \| "falando" \| "pausado", "desde": <epoch float>}`, mais o aviso opcional `"aviso": "sem_som" \| "sem_voz"` com `"aviso_desde": <epoch>` (ffplay ausente ou síntese falhando); um aviso com mais de 60 s deixou de valer |
| `fila\<time_ns>.txt` | gancho Stop | residente | texto a falar, em UTF-8 |
| `comando.json` | olho (pausar, retomar, calar) | residente | `{"acao": "pausar" \| "retomar" \| "calar", "em": <epoch>}` |
| `residente.lock` | residente | gancho e olho | trava de instância única por TRAVA DO SISTEMA (`msvcrt.locking` no Windows, `fcntl.flock` no Linux), mantida enquanto o residente vive; o SO solta quando o processo morre. Nada de PID |
| `olho.lock` | olho | olho | mesma ideia: uma janela só |
| `posicao.json` | olho | olho | `{x, y, mini}`, gravação atômica |
| `ultimo_gancho` | gancho | residente | arquivo tocado a cada gancho (mtime = atividade) |
| `erro.log` | voz e olho | pessoa | uma linha por erro: data, lugar, tipo, errno e só o nome-base do arquivo. Nunca o texto da resposta, nunca caminho completo. No máximo 50 KB, com rotação para `.1` |

O olho lê `estado.json` a cada 100 ms. Se o arquivo não existe ou é inválido, o olho mostra `dormindo`.

## Desligar

Se existir o arquivo `argos/desligado` na pasta do repositório:

- os ganchos não fazem nada;
- o residente sai;
- só nesse caso a fila é limpa.

## Requisitos que não podem falhar

São defeitos já vistos em versões anteriores. Cada um precisa de um teste que falharia sem o cuidado.

1. Duas respostas no mesmo `time_ns` não podem se sobrescrever: o nome é criado sem sobrescrever (`os.link`, com recurso para `open("x")`), somando 1 ns até ficar livre.
2. O residente, ao sair normalmente, não limpa a fila. Depois de soltar a trava, ele confere a fila de novo e, se houver texto, sobe outro residente.
3. Nenhum executável é procurado na pasta atual:
   - o `ffplay` procurado só em entradas absolutas do PATH e no WinGet;
   - o gancho chamado com o caminho absoluto do Python;
   - o `main` faz `os.chdir` para a pasta do Argos.
4. Arquivo da fila que não abre: espera, tenta no máximo 5 vezes e depois descarta, registrando no log. Nada de laço quente.
5. Gravação atômica que falha registra no log e não derruba o gancho.
6. Erro da síntese de voz ou falta do `ffplay` registra no log. Nunca falha calado.
7. Arquivos `.tmp` com mais de 60 s são apagados quando o residente inicia.
8. A transcrição é lida só no fim, com `collections.deque(f, maxlen=400)`.
9. A posição da janela é salva de forma atômica.
10. O instalador recusa caminho com `"`, `$`, crase ou `%`, põe aspas nos caminhos e faz backup do `settings.json` antes de gravar.
11. Com o `ffplay` presente, o áudio TEM de chegar ao tocador. Há um teste que prova isso com o tocador simulado.
12. O texto falado é limpo de markdown, de blocos de código e de URLs.
13. O stdin do gancho é lido em bytes e decodificado como UTF-8 com `errors="replace"`; um byte inválido nunca faz a resposta sumir. Gravação na fila com `errors="replace"` (surrogate solto não derruba o gancho).
14. Arquivo da fila ilegível (`OSError` ou `ValueError`) conta como falha das 5 tentativas; nunca derruba o residente nem gera relançamento em laço.
15. `marcar` (gravar `estado.json`) tenta de novo algumas vezes em `PermissionError` (o olho pode estar lendo).
16. No Linux, a pasta de estado é criada com modo 700 e o residente recusa pasta de outro dono.

## Ganchos do Claude Code

| Gancho | Comando | O que faz |
|---|---|---|
| `UserPromptSubmit` | `"<python>" "<repo>/argos/voz.py" trabalhando` | marca "trabalhando" e garante o residente |
| `Stop` | `"<python>" "<repo>/argos/voz.py"` | lê a resposta (`last_assistant_message`, ou a transcrição como recurso), enfileira, marca "dormindo" e garante o residente |

O residente fala a fila em ordem e marca "falando" enquanto fala. Ele também garante que o olho esteja aberto (sobe `olho.py` com o Python absoluto, sem janela de console). Ele sai sozinho quando a fila está vazia, não está pausado e nenhum gancho chegou há 10 minutos (`ultimo_gancho`); configurável em `config.json` (`minutos_ocioso`).

Comandos:
- **pausar:** para o áudio na hora; a fala atual NÃO se perde (o item só sai da fila depois de falado inteiro); grava "pausado". A pausa sobrevive a um residente novo (fica em `estado.json`). Pausa esquecida expira depois de `horas_pausa_max` (padrão 2, em `config.json`): a fila pendente é descartada, o estado volta para "dormindo" e vale a regra normal de ociosidade. `minutos_ocioso` vale de 1 a 240; fora disso volta ao padrão, com log.
- **retomar:** repete a fala atual do começo e segue a fila.
- **calar:** para o áudio e descarta a fala atual e toda a fila pendente naquele momento; não cria `desligado`.

Limites: síntese com tempo máximo de 30 s; tocador com prazo proporcional ao texto; ao estourar, mata o `ffplay` e espera ele sair (`wait`), registra no log. Arquivos `fala*.mp3` velhos também são limpos ao iniciar.

Olho: se o estado é "falando" ou "trabalhando", não há residente vivo (a trava `residente.lock` está livre) e `desde` tem mais de 2 minutos, mostra "dormindo". Sem Pillow, avisa na tela/console e no log.

## Visual (V2)

- Hexágono escuro com borda verde e vértices em pontos.
- Duas órbitas elípticas que se cruzam e 4 olhinhos pequenos sobre elas, que vigiam.
- Olho grande com íris verde e pupila hexagonal preta.

Estados:

| Estado | Como aparece |
|---|---|
| dormindo | olho fechado, com cílios e "z", e só 1 olhinho aceso |
| trabalhando | olho meio aberto; os olhinhos acendem em turnos |
| falando | olho aberto; as órbitas giram e a íris pulsa |
| pausado | pupila com duas barras de pausa, tudo mais escuro |

Há versão mini (40 px) para a janela minimizada.

**Paleta neutra:** só verde e cinza, nada de laranja.

| Uso | Cor |
|---|---|
| fundo | `#1d1f1e` |
| borda e íris | `#3ddc84` e `#2fa866` |
| órbitas | `#8a9490` |
| traços claros | `#cfd8d4` |

**Fonte:** DejaVu Sans, com licença inclusa, ou a fonte do sistema.

Referência visual, só para olhar, nunca para copiar código: `previa/v2-final.png` no repositório privado.
