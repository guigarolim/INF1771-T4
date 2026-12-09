# INF1771 – Desafio dos Drones

Trabalho final de INF1771 – Inteligência Artificial (PUC-Rio).

## Integrantes

| Nome | Matrícula |
|---|---|
| Guilherme Brito Nunes Rolim Neves | 2321412 |
| Gabriel Paes Leme | 2321248 |

**Repositório:** https://github.com/guigarolim/INF1771-T4
**Nome do bot no placar:** `Solta o Arrascaeta`

## Como executar

> **Requer Python 3.11.x.** Os arquivos `.pyc` do DevKit (`Socket/`, `dto/`, `Map/`) só carregam no Python 3.11; em outra versão aparece `bad magic number`. Nenhuma biblioteca externa é necessária.

Na pasta do projeto:

| Sistema | Comando |
|---|---|
| Windows | `py -3.11 Program.py` (ou dois cliques em `executar.bat`) |
| Linux / macOS | `python3.11 Program.py` |

- O ponto de entrada é o `Program.py` original do DevKit.
- **Servidor:** `192.168.1.3`, porta `8888`, definidos em `Bot.py` (atributos `host` e `port` da classe `Bot`). Para usar o servidor de treino, troque o `host` por `atari.icad.puc-rio.br`.
- O log das ações aparece na tela e também é gravado em `partida_AAAAMMDD_HHMMSS.log`.
- O programa participa de todas as partidas seguidas e não termina sozinho (Ctrl+C para encerrar).
- **Mantenha o programa aberto entre as partidas:** a memória de tesouros vale enquanto ele estiver rodando.

## Explicação do projeto

### Técnica escolhida

A técnica principal é uma **Máquina de Estados Finita (FSM)**. O jogo exige comportamentos bem diferentes (explorar, coletar, lutar, fugir, recuperar energia), cada um disparado por sensores, e a FSM deixa explícito qual comportamento vale em cada momento e qual tem prioridade.

Dentro dos estados, três técnicas auxiliares da lista do enunciado:

- **Lógico:** inferência de quais células são seguras (sem poço e sem teletransporte).
- **Busca:** BFS para planejar os caminhos.
- **Waypoints:** memória das coordenadas onde houve tesouros em partidas anteriores.

Também avaliamos Incerteza, Aprendizado de Máquina e Fuzzy. Foram descartadas por custo e falta de dados de treino, e porque a inferência lógica e limiares simples de energia já resolveram os problemas que elas atacariam.

### Máquina de estados

A cada decisão, `proximo_estado()` (em `GameAI.py`) testa as condições em ordem de prioridade e fica com a primeira verdadeira. O estado escolhido executa a ação do seu método `acao_<estado>()`, e toda troca aparece no log como `TRANSICAO A -> B (motivo)`.

1. **ATACANDO** – inimigo na mira (`enemy#n`) e energia ≥ 70. Atira; depois de 3 tiros seguidos sem acerto, para por 3 s.
2. **FUGINDO** – levou dano, ou inimigo na mira sem condição segura de combate. Sai da linha de tiro com o mínimo de ações.
3. **COLETANDO** – tesouro na célula atual, ou power-up com energia ≤ 70. Pega o item.
4. **ALERTA** – passos de inimigo próximos (`steps`). Gira até 3 vezes procurando o inimigo com o sensor de mira.
5. **RECUPERANDO** – energia ≤ 50 e power-up conhecido. Vai até ele; só sai com energia ≥ 80 (histerese).
6. **DESTRAVANDO** – movimento repetitivo detectado (16 passos em 4 células ou menos). Troca de alvo.
7. **EXPLORANDO** – estado padrão. Vai a um tesouro lembrado ou à célula segura não visitada mais próxima.

Em qualquer estado: nenhuma ação é enviada com o agente morto ou fora do `Game`, e o agente nunca entra numa célula sem prova de que não há poço.

### Segurança (inferência lógica)

Toda célula começa **sem informação**, e falta de informação nunca conta como segurança. Uma célula só é considerada sem poço se:

- o agente já esteve nela; ou
- o agente esteve numa célula vizinha e **não** sentiu `breeze` ali.

A mesma regra vale para `flash` e teletransporte. Se uma célula com brisa tem um único vizinho que ainda pode ser poço, esse vizinho é marcado como poço com certeza (raciocínio do mundo de Wumpus). Teletransporte incerto só é aceito quando não há nenhuma alternativa, porque teletransporte não mata e poço mata.

### Navegação (BFS)

A busca em largura roda sobre estados **(x, y, direção)**, porque virar também custa 1 ponto. Assim o caminho encontrado é o de menor número de ações, e a ré aparece quando é mais barata. A busca só passa por células provadas seguras e leva cerca de 20 ms no mapa inteiro (59 × 34 × 4 estados).

### Sincronização com o servidor

As respostas do servidor chegam em outra thread, então o agente poderia decidir com a observação da célula anterior. Uma ação só conta como concluída quando chega um status que mostra o efeito dela (posição, direção, score ou energia mudou) e, depois dele, uma observação nova. Até lá, `GetDecision()` devolve `""`, que não envia nada nem custa pontos.

### Combate, fuga e memória de perigo

- Só ataca com energia ≥ 70: no servidor, cada duelo custou de 30 a 50 de energia, e a morte encerra a partida.
- A célula onde o agente levou dano e a linha de tiro de um inimigo visto ficam marcadas como zonas de perigo, evitadas pela fuga e pela BFS.
- Dois danos no mesmo eixo indicam a linha do atirador; a fuga então sai pela lateral.
- Fora da zona de perigo, o agente espera parado em vez de continuar andando.

### Coleta, energia e memória de tesouros

- `blueLight` e `weakLight` são sempre pegos; `redLight` (power-up) só com energia ≤ 70, porque com energia cheia o item é desperdiçado.
- No servidor de treino, os tesouros reaparecem nas mesmas coordenadas a cada partida. O agente guarda essas coordenadas num conjunto separado do mapa e, nas partidas seguintes, vai direto a elas.
- A memória só define o **destino**: o caminho continua sendo da BFS, apenas por células provadas seguras na partida atual. Se um waypoint estiver vazio, ele é descartado naquela partida.

### Desenvolvimento e resultados

1. Um agente de diagnóstico, com log bruto das mensagens, confirmou o protocolo real e os custos de cada ação antes de qualquer estratégia.
2. A implementação foi feita em etapas (memória e segurança, BFS, FSM), com testes unitários.
3. Cada versão foi testada em partidas completas no servidor de treino, e os logs guiaram os ajustes.
4. Situações que não dava para provocar no servidor (atiradores em várias posições, energia baixa, tesouros que somem) foram testadas num simulador local.

| Versão | Mudança | Score nas partidas completas |
|---|---|---|
| v1 | FSM + inferência lógica + BFS | 4555; 4056; 5353 |
| v2 | Fuga com inferência da linha de tiro; correção na recuperação de energia | 5235; 6393 |
| v3 | Memória de tesouros (waypoints) | 5384 (sem memória); 6224; 6925 |
| v3.1 (final) | Combate só com energia ≥ 70 | 2621 (sem memória); 6331; 5607 |

Nas partidas com memória de tesouros, a média foi de cerca de 6270 pontos, contra cerca de 4800 sem memória. Em todas as partidas reais: nenhuma queda em poço e nenhum ciclo de movimento; a versão final não morreu em nenhuma partida. As posições iniciais e os adversários variaram entre sessões, então essas comparações não são controladas.

### Limitações

- O agente só percebe um item pisando nele, então explorar custa 1 ponto por célula.
- Com um único dano, não dá para saber de que lado veio o tiro.
- Paredes só são descobertas ao bater nelas (`blocked`).
- A memória de tesouros depende de o mapa ser o mesmo e se perde ao fechar o programa.
- Os limiares de energia foram calibrados contra os bots do servidor de treino.

## Arquivos

| Arquivo | Conteúdo |
|---|---|
| `GameAI.py` | Máquina de estados: interpretação das observações, sincronização das ações, decisões e log |
| `Mapa.py` | Memória do mapa da partida, inferência de segurança, zonas de perigo e BFS |
| `Bot.py` | Do DevKit, com 2 correções de bug marcadas com `CORRECAO` e o nome do bot |
| `Program.py`, `run.bat`, `Socket/`, `dto/`, `Map/` | DevKit original, sem alterações |
| `devkit_original/` | Cópia intacta do DevKit fornecido |
| `Diagnostico.py`, `GameAIDiagnostico.py` | Ferramenta usada para verificar o protocolo do servidor (não é o agente) |
| `executar.bat` | Atalho para Windows |

Os parâmetros da estratégia (limiares de energia e tempos) ficam no topo do `GameAI.py`.
