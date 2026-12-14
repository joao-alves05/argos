# Argos

Voz e olho para o Claude Code no Windows, e um time de subagentes.

![O olho do Argos](docs/argos.png)

- **Voz:** lê em voz alta a resposta do agente quando ele termina.
- **Olho:** uma janelinha sempre por cima que mostra se o agente está dormindo, trabalhando ou falando.
- **Time:** doze subagentes em que quem cria não revisa. Veja [agents/README.md](agents/README.md).

## Precisa ter

- Python 3.11 ou mais novo
- `pip install -r requirements.txt` (instala pillow e edge-tts)
- ffplay: `winget install Gyan.FFmpeg`

> **Privacidade:** a voz usa o edge-tts, que envia o texto de cada resposta ao serviço de voz da Microsoft, na nuvem. Se você não quer que o texto saia da sua máquina, não ligue a voz.

## Instalar

```sh
python instalar.py
```

Mostra o trecho que vai entrar no `settings.json` do Claude Code, sem gravar nada. Para aplicar (com backup do arquivo atual):

```sh
python instalar.py --aplicar
```

O backup fica ao lado do original, em `~/.claude/settings.json.bak-<data e hora>`. Ele pode conter segredos que estavam no seu `settings.json`: não compartilhe esse arquivo e apague-o quando não precisar mais dele.

## Usar

Abra o Claude Code normalmente. O residente da voz sobe com o primeiro pedido e abre o olho sozinho, numa janela só, sem precisar rodar nada à parte. Ao mandar um pedido, o olho mostra "trabalhando"; quando a resposta chega, a voz lê o texto. Pelo olho dá para pausar, retomar e calar.

## Desligar

Crie o arquivo vazio `argos/desligado`. Os ganchos param de agir até você apagar o arquivo.

## Licença

[MIT](LICENSE)
