"""Diagnostico.py: inicia o Bot do DevKit com o agente de diagnostico e grava log bruto.

Uso:
    python Diagnostico.py                 (servidor de treino do Bot.py)
    python Diagnostico.py 127.0.0.1       (outro servidor)

Nao altera Bot.py nem GameAI.py: apenas registra as mensagens trocadas com o servidor
e troca a IA usada pelo Bot antes de cria-lo.
"""

import logging
import sys
import time

import Bot as modulo_bot
from Socket.HandleClient import HandleClient
from GameAIDiagnostico import GameAIDiagnostico

arquivo_log = time.strftime("diagnostico_%Y%m%d_%H%M%S.log")

formato = logging.Formatter("%(asctime)s.%(msecs)03d %(name)-6s %(message)s", "%H:%M:%S")

saida_arquivo = logging.FileHandler(arquivo_log, encoding="utf-8")
saida_arquivo.setLevel(logging.DEBUG)
saida_arquivo.setFormatter(formato)

saida_tela = logging.StreamHandler(sys.stdout)
saida_tela.setLevel(logging.INFO)
saida_tela.setFormatter(formato)

raiz = logging.getLogger()
raiz.setLevel(logging.DEBUG)
raiz.addHandler(saida_arquivo)
raiz.addHandler(saida_tela)

bruto = logging.getLogger("bruto")

# registra toda mensagem recebida (antes do filtro por ";" do HandleClient)
processar_original = HandleClient.processCommand
def processar_com_log(self, command):
    bruto.debug("<< %r", command)
    return processar_original(self, command)
HandleClient.processCommand = processar_com_log

# registra toda mensagem enviada
enviar_original = HandleClient.sendMsg
def enviar_com_log(self, msg):
    bruto.debug(">> %r", msg)
    return enviar_original(self, msg)
HandleClient.sendMsg = enviar_com_log

modulo_bot.GameAI = GameAIDiagnostico

if len(sys.argv) > 1:
    modulo_bot.Bot.host = sys.argv[1]

logging.getLogger("agente").info("Log completo em: %s (servidor %s:%d)",
                                 arquivo_log, modulo_bot.Bot.host, modulo_bot.Bot.port)
bot = modulo_bot.Bot()
