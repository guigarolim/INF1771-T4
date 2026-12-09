# INF1771 – Desafio dos Drones

**Dupla:** Guilherme e Gabriel · **Nome do bot no placar:** `Guilherme e Gabriel`

Agente para o trabalho final de INF1771 (Inteligência Artificial, PUC-Rio).

- **Técnica principal:** Máquina de Estados Finita (FSM), em `GameAI.py`.
- **Técnicas auxiliares:** inferência lógica de segurança (poços e teletransportes), busca em largura (BFS) e memória de tesouros entre partidas (waypoints), em `Mapa.py` e `GameAI.py`.

## Como executar

> **Requer Python 3.11.x.** Os arquivos `.pyc` do DevKit (`Socket/`, `dto/`, `Map/`) só carregam no Python 3.11; em outra versão aparece `bad magic number`. Nenhuma biblioteca externa é necessária.

Na pasta do projeto:

| Sistema | Comando |
|---|---|
| Windows | `py -3.11 Program.py` (ou dois cliques em `executar.bat`) |
| Linux / macOS | `python3.11 Program.py` |

- O ponto de entrada é o `Program.py` original do DevKit.
- **Servidor:** `atari.icad.puc-rio.br`, porta `8888`, definidos em `Bot.py` (atributos `host` e `port` da classe `Bot`). Para outro servidor, altere só o `host`.
- O log das ações aparece na tela e também é gravado em `partida_AAAAMMDD_HHMMSS.log`.
- O programa não termina sozinho: ele participa de todas as partidas seguidas. Encerre com Ctrl+C.
- **Mantenha o programa aberto entre as partidas:** a memória de tesouros vale enquanto ele estiver rodando.

## Arquivos

| Arquivo | Conteúdo |
|---|---|
| `GameAI.py` | Máquina de estados: interpretação das observações, sincronização das ações, decisões e log |
| `Mapa.py` | Memória do mapa da partida, inferência de segurança, zonas de perigo e BFS |
| `Bot.py` | Do DevKit, com 2 correções de bug marcadas com `CORRECAO` e o nome do bot |
| `Program.py`, `run.bat`, `Socket/`, `dto/`, `Map/` | DevKit original, sem alterações |
| `devkit_original/` | Cópia intacta do DevKit fornecido |
| `Diagnostico.py`, `GameAIDiagnostico.py` | Ferramenta usada para verificar o protocolo real do servidor (não é o agente) |
| `executar.bat` | Atalho para Windows |

## Estados da FSM (ordem de prioridade)

1. **ATACANDO** – inimigo na mira e energia ≥ 70.
2. **FUGINDO** – levou dano, ou inimigo na mira sem condição segura de combate.
3. **COLETANDO** – tesouro na célula atual (power-up só com energia ≤ 70).
4. **ALERTA** – passos de inimigo próximos: gira para procurá-lo com o sensor de mira.
5. **RECUPERANDO** – energia ≤ 50 e power-up conhecido: vai até ele (sai com energia ≥ 80).
6. **DESTRAVANDO** – movimento repetitivo detectado: troca de alvo.
7. **EXPLORANDO** – vai a tesouros lembrados (waypoints) ou à célula segura não visitada mais próxima.

Regras válidas em qualquer estado: nenhuma ação é enviada com o agente morto ou fora do `Game`, e o agente nunca entra numa célula sem prova de que não há poço.

Os parâmetros (limiares de energia e tempos) ficam no topo do `GameAI.py`.
