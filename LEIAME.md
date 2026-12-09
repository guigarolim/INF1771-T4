# INF1771 – Desafio dos Drones

Agente para o trabalho final de INF1771 (Inteligência Artificial, PUC-Rio).

**Técnica principal:** Máquina de Estados Finita (FSM).
**Técnicas auxiliares:** inferência lógica de segurança (poços e teletransportes),
busca em largura (BFS) para navegação e memória de tesouros entre partidas (waypoints).

## Requisito
Python **3.11.x** (os `.pyc` do DevKit só carregam nessa versão).

## Como executar
Na pasta do projeto, dê dois cliques em `executar.bat`, ou rode no terminal:
```
py -3.11 Program.py
```
- O servidor e a porta (`atari.icad.puc-rio.br:8888`) e o nome do bot ficam no topo do `Bot.py`.
- O log de ações aparece na tela e é gravado em `partida_AAAAMMDD_HHMMSS.log`.
- Não feche o programa entre partidas: a memória de tesouros só existe enquanto ele está aberto.
- No Windows, não clique dentro da janela do terminal durante o jogo (isso pausa o programa).

## Arquivos
| Arquivo | Conteúdo |
|---|---|
| `GameAI.py` | Máquina de estados: interpretação das observações, sincronização das ações, decisões e log |
| `Mapa.py` | Memória do mapa da partida, inferência de segurança, zonas de perigo e BFS |
| `Bot.py` | Do DevKit, com 2 correções marcadas com `CORRECAO` e o nome do bot |
| `Program.py`, `run.bat`, `Socket/`, `dto/`, `Map/` | DevKit original, sem alterações |
| `devkit_original/` | Cópia intacta do DevKit do professor |
| `Diagnostico.py`, `GameAIDiagnostico.py` | Ferramenta usada para verificar o protocolo real do servidor (`py -3.11 Diagnostico.py`) |
| `executar.bat` | Atalho para rodar o agente com Python 3.11 |

## Estados da FSM (ordem de prioridade)
1. **ATACANDO** – inimigo na mira e energia ≥ 70.
2. **FUGINDO** – levou dano, ou inimigo na mira sem condição segura de combate.
3. **COLETANDO** – tesouro na célula atual (power-up só com energia ≤ 70).
4. **ALERTA** – passos de inimigo próximos: gira para procurá-lo com o sensor de mira.
5. **RECUPERANDO** – energia ≤ 50 e power-up conhecido: vai até ele (sai com energia ≥ 80).
6. **DESTRAVANDO** – movimento repetitivo detectado: troca de alvo.
7. **EXPLORANDO** – vai a tesouros lembrados (waypoints) ou à célula segura não visitada mais próxima.

Os parâmetros (limiares de energia, tempos) ficam no topo do `GameAI.py`.

## Restaurar o DevKit original
Copie os arquivos de `devkit_original/` por cima dos da pasta principal.
