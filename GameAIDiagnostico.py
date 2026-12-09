"""GameAIDiagnostico.py: agente usado apenas para verificar o protocolo real do servidor.

Executa um roteiro curto e cauteloso e registra o efeito de cada acao:
  1. fica parado alguns ciclos (mede se observar/pedir status custa pontos);
  2. gira 4 vezes para a direita (confere direcao e custo de virar);
  3. anda com cautela, so entrando em celulas vizinhas de uma celula sem brisa e sem flash;
     testa pegar quando ve luz e atira poucas vezes para medir o custo do tiro.
Nao e a estrategia final.
"""

import logging
import random
import threading
import time

from GameAI import GameAI

log = logging.getLogger("agente")

CICLOS_PARADO = 50          # ~5 s com o timer de 0.1 s do Bot
TEMPO_MAX_ESPERA = 1.0      # segundos esperando o efeito da acao
MAX_TIROS = 3

OBS_CONHECIDAS = {"blocked", "steps", "breeze", "flash", "bluelight", "redlight",
                  "greenlight", "weaklight", "enemy", "damage", "hit"}
LUZES = {"bluelight", "redlight", "greenlight", "weaklight"}


class GameAIDiagnostico(GameAI):

    def __init__(self):
        self.lock = threading.Lock()

        # observacoes temporarias (celula atual)
        self.obs_atual = []

        # sincronizacao: apos uma acao, espera um status que mostre o efeito dela
        # e, depois dele, uma observacao nova (ambos ja posteriores a acao)
        self.espera = "livre"       # livre | status | observacao
        self.inicio_espera = 0.0
        self.decisoes = 0
        self.obs_recebidas = 0

        # dados da acao em andamento
        self.ultima_acao = ""      # acao enviada e ainda nao confirmada
        self.acao_anterior = ""    # ultima acao ja concluida
        self.pos_antes = (0, 0)
        self.dir_antes = ""
        self.score_antes = 0
        self.energia_antes = 0

        # roteiro
        self.fase = "parado"
        self.contador = 0
        self.score_inicio_parado = None
        self.giros = 0
        self.tiros = 0
        self.movimentos = 0
        self.voltar_e_virar = False

        # informacoes coletadas
        self.ultimo_estado = None
        self.tipos_vistos = set()
        self.tentou_pegar = set()
        self.deltas_por_acao = {}
        self.min_xy = [10**6, 10**6]
        self.max_xy = [-1, -1]

    # ------------------------------------------------------------------
    # Entradas vindas do Bot (thread de rede)
    # ------------------------------------------------------------------

    def SetStatus(self, x, y, dir, state, score, energy):
        with self.lock:
            self.SetPlayerPosition(x, y)
            self.dir = dir.lower()
            self.state = state
            self.score = score
            self.energy = energy
            if self.espera == "status" and (score != self.score_antes or dir.lower() != self.dir_antes
                                            or (x, y) != self.pos_antes):
                self.espera = "observacao"
            if state != self.ultimo_estado:
                log.info("Estado do jogador: %s -> %s (pos=(%d,%d) score=%d energia=%d)",
                         self.ultimo_estado, state, x, y, score, energy)
                self.ultimo_estado = state
            self.min_xy = [min(self.min_xy[0], x), min(self.min_xy[1], y)]
            self.max_xy = [max(self.max_xy[0], x), max(self.max_xy[1], y)]

    def GetObservations(self, o):
        with self.lock:
            # hit/damage chegam por aqui de forma assincrona (mensagens "h" e "d"):
            # nao podem apagar as observacoes da celula atual
            if o == ["hit"] or o == ["damage"]:
                log.info("Notificacao: %s (score=%d energia=%d)", o[0], self.score, self.energy)
                return

            self.obs_atual = [s.strip() for s in o if s.strip() != ""]
            self.obs_recebidas += 1
            if self.espera == "observacao":
                self.espera = "livre"
            for s in self.obs_atual:
                tipo = s.split("#")[0].lower()
                if tipo not in self.tipos_vistos:
                    marca = "" if tipo in OBS_CONHECIDAS else "  <-- NAO DOCUMENTADA"
                    log.info("Primeira vez vendo a observacao: '%s'%s", s, marca)
                    self.tipos_vistos.add(tipo)

    def GetObservationsClean(self):
        with self.lock:
            self.obs_atual = []
            self.obs_recebidas += 1
            if self.espera == "observacao":
                self.espera = "livre"

    # ------------------------------------------------------------------
    # Decisao (thread do timer do Bot)
    # ------------------------------------------------------------------

    def GetDecision(self):
        with self.lock:
            self.decisoes += 1

            if self.ultima_acao != "":
                if self.espera != "livre":
                    if time.time() - self.inicio_espera < TEMPO_MAX_ESPERA:
                        return ""
                    log.warning("Tempo esgotado esperando efeito de '%s' (etapa: %s)",
                                self.ultima_acao, self.espera)
                    self.espera = "livre"
                self.registrar_resultado()
                self.acao_anterior = self.ultima_acao
                self.ultima_acao = ""

            acao = self.escolher_acao()

            if acao != "":
                self.ultima_acao = acao
                self.pos_antes = (self.player.x, self.player.y)
                self.dir_antes = self.dir
                self.score_antes = self.score
                self.energia_antes = self.energy
                self.espera = "status"
                self.inicio_espera = time.time()
                log.info("ACAO %-14s pos=(%d,%d) dir=%s score=%d energia=%d obs=%s fase=%s",
                         acao, self.player.x, self.player.y, self.dir, self.score,
                         self.energy, self.obs_atual, self.fase)
            return acao

    def registrar_resultado(self):
        delta = self.score - self.score_antes
        self.deltas_por_acao.setdefault(self.ultima_acao, []).append(delta)
        log.info("  resultado: pos=(%d,%d) dir=%s score=%d (delta=%+d) energia=%d obs=%s espera=%.2fs",
                 self.player.x, self.player.y, self.dir, self.score, delta, self.energy,
                 self.obs_atual, time.time() - self.inicio_espera)

        if self.ultima_acao in ("andar", "andar_re"):
            dist = abs(self.player.x - self.pos_antes[0]) + abs(self.player.y - self.pos_antes[1])
            if dist > 1:
                log.info("  salto de posicao detectado (%d passos): possivel teletransporte", dist)

        total = sum(len(v) for v in self.deltas_por_acao.values())
        if total % 20 == 0:
            self.imprimir_resumo()

    def imprimir_resumo(self):
        log.info("===== RESUMO DO DIAGNOSTICO =====")
        for acao, deltas in self.deltas_por_acao.items():
            log.info("  %-14s n=%3d  deltas distintos=%s", acao, len(deltas), sorted(set(deltas)))
        log.info("  observacoes vistas: %s", sorted(self.tipos_vistos))
        log.info("  faixa de posicoes: x=[%d..%d] y=[%d..%d]",
                 self.min_xy[0], self.max_xy[0], self.min_xy[1], self.max_xy[1])
        log.info("  pedidos de observacao=%d respostas recebidas=%d", self.decisoes, self.obs_recebidas)

    # ------------------------------------------------------------------
    # Roteiro de testes
    # ------------------------------------------------------------------

    def tipos_atuais(self):
        return {s.split("#")[0].lower() for s in self.obs_atual}

    def escolher_acao(self):
        tipos = self.tipos_atuais()

        if self.fase == "parado":
            if self.score_inicio_parado is None:
                self.score_inicio_parado = self.score
            self.contador += 1
            if self.contador >= CICLOS_PARADO:
                log.info("Parado por %d ciclos: score %d -> %d (delta=%+d)",
                         CICLOS_PARADO, self.score_inicio_parado, self.score,
                         self.score - self.score_inicio_parado)
                self.fase = "girar"
            return ""

        if self.fase == "girar":
            if self.giros < 4:
                self.giros += 1
                return "virar_direita"
            self.fase = "andar"

        return self.andar_com_cautela(tipos)

    def andar_com_cautela(self, tipos):
        pos = (self.player.x, self.player.y)

        if "enemy" in tipos and self.tiros < MAX_TIROS:
            self.tiros += 1
            return "atacar"

        if tipos & LUZES and pos not in self.tentou_pegar:
            self.tentou_pegar.add(pos)
            if "bluelight" in tipos:
                return "pegar_ouro"
            if "redlight" in tipos:
                return "pegar_powerup"
            return "pegar_anel"

        perigo = "breeze" in tipos or "flash" in tipos

        if perigo:
            if self.acao_anterior == "andar":
                # volta para a celula anterior, que nao tinha perigo
                self.voltar_e_virar = True
                return "andar_re"
            if self.acao_anterior == "andar_re":
                return random.choice(["virar_direita", "virar_esquerda"])
            # comecou numa celula com perigo: nao arrisca andar
            if self.contador % 50 == 0:
                log.info("Celula atual tem perigo e nao ha celula segura conhecida; aguardando.")
            self.contador += 1
            return ""

        if "blocked" in tipos or self.voltar_e_virar:
            self.voltar_e_virar = False
            return random.choice(["virar_direita", "virar_esquerda"])

        # teste de tiro sem inimigo, uma unica vez, para medir o custo
        if self.movimentos == 20 and self.tiros == 0:
            self.movimentos += 1
            self.tiros += 1
            return "atacar"

        self.movimentos += 1
        return "andar"
