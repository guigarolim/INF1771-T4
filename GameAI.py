#!/usr/bin/env python

"""GameAI.py: INF1771 GameAI File - Where Decisions are made."""
#############################################################
#Copyright 2020 Augusto Baffa
#
#Permission is hereby granted, free of charge, to any person obtaining a copy of this software and associated documentation files (the "Software"), to deal in the Software without restriction, including without limitation the rights to use, copy, modify, merge, publish, distribute, sublicense, and/or sell copies of the Software, and to permit persons to whom the Software is furnished to do so, subject to the following conditions:
#
#The above copyright notice and this permission notice shall be included in all copies or substantial portions of the Software.
#
#THE SOFTWARE IS PROVIDED "AS IS", WITHOUT WARRANTY OF ANY KIND, EXPRESS OR IMPLIED, INCLUDING BUT NOT LIMITED TO THE WARRANTIES OF MERCHANTABILITY, FITNESS FOR A PARTICULAR PURPOSE AND NONINFRINGEMENT. IN NO EVENT SHALL THE AUTHORS OR COPYRIGHT HOLDERS BE LIABLE FOR ANY CLAIM, DAMAGES OR OTHER LIABILITY, WHETHER IN AN ACTION OF CONTRACT, TORT OR OTHERWISE, ARISING FROM, OUT OF OR IN CONNECTION WITH THE SOFTWARE OR THE USE OR OTHER DEALINGS IN THE SOFTWARE.
#
#############################################################
__author__      = "Augusto Baffa"
__copyright__   = "Copyright 2020, Rio de janeiro, Brazil"
__license__ = "GPL"
__version__ = "1.0.0"
__email__ = "abaffa@inf.puc-rio.br"
#############################################################
# Agente INF1771 - Desafio dos Drones
# Tecnica principal: Maquina de Estados Finita (FSM).
# Auxiliares: memoria do mapa com inferencia logica de seguranca e BFS (Mapa.py).
#############################################################

import logging
import threading
import time
from collections import deque
from Map.Position import Position
from typing import List
from Mapa import Mapa, DIRECOES, DESLOCAMENTO

log = logging.getLogger("agente")

# Parametros da estrategia (ajustar com base nos testes no servidor)
TEMPO_MAX_ESPERA = 1.0         # s esperando o efeito de uma acao
ENERGIA_MIN_ATAQUE = 70        # nao inicia combate abaixo disso (no servidor, duelos custaram 30-50 de energia)
ENERGIA_DUELO = 70             # sob fogo, so revida acima disso (fugir leva ~0.5 s = ~5 tiros de um atirador rapido)
TIROS_SEM_ACERTO = 3           # tiros seguidos sem "hit" antes de desistir do alvo
PAUSA_APOS_DESISTIR = 3.0      # s sem atirar depois de desistir
TEMPO_SOB_FOGO = 1.5           # s apos um "damage" em que o agente se considera sob fogo
PASSOS_FUGA = 3                # acoes minimas no estado FUGINDO
ENERGIA_BUSCAR_POWERUP = 50    # abaixo disso vai atras de power-up conhecido
ENERGIA_RECUPERADA = 80        # sai de RECUPERANDO acima disso
ENERGIA_PEGAR_POWERUP = 70     # so pega power-up no chao com energia ate esse valor
TEMPO_NOVA_TENTATIVA = 30.0    # s antes de tentar pegar de novo na mesma celula
JANELA_LOOP = 16               # ultimas posicoes usadas para detectar ciclos
CELULAS_DISTINTAS_LOOP = 4
PASSOS_DESTRAVANDO = 8
TEMPO_IGNORAR_ALVO = 30.0
USAR_WAYPOINTS = True          # memoria de tesouros entre partidas (False = desliga a memoria de tesouros)


def configurar_log():
    raiz = logging.getLogger()
    if raiz.handlers:
        return
    formato = logging.Formatter("%(asctime)s %(message)s", "%H:%M:%S")
    arquivo = logging.FileHandler(time.strftime("partida_%Y%m%d_%H%M%S.log"), encoding="utf-8")
    arquivo.setFormatter(formato)
    tela = logging.StreamHandler()
    tela.setFormatter(formato)
    raiz.setLevel(logging.INFO)
    raiz.addHandler(arquivo)
    raiz.addHandler(tela)


# <summary>
# Game AI Example
# </summary>
class GameAI():

    player = Position()
    state = "ready"
    dir = "north"
    score = 0
    energy = 0

    def __init__(self):
        configurar_log()
        self.lock = threading.Lock()
        # memoria historica: coordenadas onde ja houve tesouro, mantida entre partidas
        # enquanto o programa estiver aberto. Separada do Mapa: nao diz nada sobre seguranca.
        self.tesouros_historicos = set()
        self.acoes_por_estado = {
            "EXPLORANDO": self.acao_explorar,
            "COLETANDO": self.acao_coletar,
            "ALERTA": self.acao_alerta,
            "ATACANDO": self.acao_atacar,
            "FUGINDO": self.acao_fugir,
            "RECUPERANDO": self.acao_recuperar,
            "DESTRAVANDO": self.acao_destravar,
        }
        self.nova_partida()

    def nova_partida(self):
        self.mapa = Mapa()
        self.estado_fsm = "EXPLORANDO"
        self.waypoints_descartados = set()   # waypoints ja visitados nesta partida
        self.waypoint_atual = None

        # observacoes temporarias da celula atual (substituidas a cada "o")
        self.obs = []
        self.obs_nova = False
        self.status_recebido = False
        self.obs_recebida = False

        # sincronizacao das acoes
        self.acao_pendente = ""
        self.espera = "livre"          # livre | status | observacao
        self.inicio_espera = 0.0
        self.antes = None              # (pos, dir, score, energia) no envio da acao
        self.celula_alvo = None        # celula onde andar/andar_re tentou entrar
        self.ignorar_proximo_status = False
        self.hit_desde_acao = False

        # combate e perigo
        self.ultimo_dano = 0.0
        self.score_antes_hit = None
        self.tiros_sem_acerto = 0
        self.sem_atirar_ate = 0.0

        # contadores dos estados
        self.passos_fuga = 0
        self.recuperando_energia = False   # persiste mesmo se a FSM passar por COLETANDO
        self.lateral_falhou = False        # tentativa de sair pela lateral bateu em parede nesta fuga
        self.instante_mov_fuga = 0.0       # ultimo deslocamento feito no estado FUGINDO
        self.giros_varredura = 0
        self.celula_varrida = None
        self.passos_destravando = 0
        self.historico = deque(maxlen=JANELA_LOOP)
        self.alvo = None
        self.alvos_ignorados = {}
        self.tentativas_pegar = {}
        self.ocioso_avisado = False
        self.morto_avisado = False

        self.estatisticas = {"acoes": 0, "tiros": 0, "acertos": 0, "danos": 0, "pegar": 0,
                             "bloqueios": 0, "teleportes": 0, "loops": 0,
                             "waypoints_com_item": 0, "waypoints_vazios": 0}
        self.variacoes_acerto = []

    # <summary>
    # Refresh player status
    # </summary>
    # <param name="x">player position x</param>
    # <param name="y">player position y</param>
    # <param name="dir">player direction</param>
    # <param name="state">player state</param>
    # <param name="score">player score</param>
    # <param name="energy">player energy</param>
    def SetStatus(self, x: int, y: int, dir: str, state: str, score: int, energy: int):
        with self.lock:
            # nova partida: o servidor volta o jogador para "ready"
            if state == "ready" and self.mapa.visitas:
                self.imprimir_resumo("fim da partida")
                self.nova_partida()

            self.SetPlayerPosition(x, y)
            self.dir = dir.lower()

            self.state = state
            self.score = score
            self.energy = energy
            self.status_recebido = True

            # status enviado pelo servidor logo apos "h" ou "d": nao e efeito da nossa acao
            if self.ignorar_proximo_status:
                self.ignorar_proximo_status = False
                if self.score_antes_hit is not None:
                    variacao = score - self.score_antes_hit
                    self.variacoes_acerto.append(variacao)
                    log.info("  ACERTO: variacao de score %+d (acertos ate agora: %s)",
                             variacao, self.variacoes_acerto)
                    self.score_antes_hit = None
                if self.espera == "status" and self.acao_pendente == "atacar" and self.hit_desde_acao:
                    self.espera = "observacao"     # o acerto so pode ser efeito do nosso tiro
                elif self.antes is not None:
                    pos, d, _, _ = self.antes
                    self.antes = (pos, d, score, energy)
                return

            if self.espera == "status" and self.status_mudou():
                self.espera = "observacao"

    def status_mudou(self):
        pos, d, score, energia = self.antes
        return (self.pos() != pos or self.dir != d or self.score != score or self.energy != energia)


    # <summary>
    # Get list of observable adjacent positions
    # </summary>
    # <returns>List of observable adjacent positions</returns>
    def GetCurrentObservableAdjacentPositions(self) -> List[Position]:
        return self.GetObservableAdjacentPositions(self.player)

    def GetObservableAdjacentPositions(self, pos):
        ret = []

        ret.append(Position(pos.x - 1, pos.y))
        ret.append(Position(pos.x + 1, pos.y))
        ret.append(Position(pos.x, pos.y - 1))
        ret.append(Position(pos.x, pos.y + 1))

        return ret


    # <summary>
    # Get list of all adjacent positions (including diagonal)
    # </summary>
    # <returns>List of all adjacent positions (including diagonal)</returns>
    def GetAllAdjacentPositions(self):

        ret = []

        ret.append(Position(self.player.x - 1, self.player.y - 1))
        ret.append(Position(self.player.x, self.player.y - 1))
        ret.append(Position(self.player.x + 1, self.player.y - 1))

        ret.append(Position(self.player.x - 1, self.player.y))
        ret.append(Position(self.player.x + 1, self.player.y))

        ret.append(Position(self.player.x - 1, self.player.y + 1))
        ret.append(Position(self.player.x, self.player.y + 1))
        ret.append(Position(self.player.x + 1, self.player.y + 1))

        return ret

    def NextPositionAhead(self, steps):
        ret = None
        if self.dir == "north":
            ret = Position(self.player.x, self.player.y - steps)
        elif self.dir == "east":
            ret = Position(self.player.x + steps, self.player.y)
        elif self.dir == "south":
            ret = Position(self.player.x, self.player.y + steps)
        elif self.dir == "west":
            ret = Position(self.player.x - steps, self.player.y)
        return ret

    # <summary>
    # Get next forward position
    # </summary>
    # <returns>next forward position</returns>
    def NextPosition(self) -> Position:
        return self.NextPositionAhead(1)

    def NextPosition(self):

        ret = None

        if self.dir == "north":
            ret = Position(self.player.x, self.player.y - 1)

        elif self.dir == "east":
                ret = Position(self.player.x + 1, self.player.y)

        elif self.dir == "south":
                ret = Position(self.player.x, self.player.y + 1)

        elif self.dir == "west":
                ret = Position(self.player.x - 1, self.player.y)

        return ret


    # <summary>
    # Player position
    # </summary>
    # <returns>player position</returns>
    def GetPlayerPosition(self):
        return Position(self.player.x, self.player.y)


    # <summary>
    # Set player position
    # </summary>
    # <param name="x">x position</param>
    # <param name="y">y position</param>
    def SetPlayerPosition(self, x: int, y: int):
        self.player.x = x
        self.player.y = y


    # <summary>
    # Observations received
    # </summary>
    # <param name="o">list of observations</param>
    def GetObservations(self, o):
        with self.lock:
            # "hit" e "damage" chegam de forma assincrona (mensagens "h" e "d" do Bot)
            # e nao podem apagar as observacoes da celula atual
            if o == ["hit"]:
                self.estatisticas["acertos"] += 1
                self.tiros_sem_acerto = 0
                self.score_antes_hit = self.score
                self.hit_desde_acao = True
                self.ignorar_proximo_status = True
                log.info("  HIT: acertamos um inimigo")
                return
            if o == ["damage"]:
                self.estatisticas["danos"] += 1
                self.ultimo_dano = time.time()
                self.mapa.registrar_dano(self.pos())
                self.ignorar_proximo_status = True
                log.info("  DAMAGE: fomos atingidos (energia antes: %d)", self.energy)
                return

            # o Bot so chama GetObservationsClean quando a lista vem vazia,
            # entao a limpeza das observacoes anteriores e feita aqui
            self.obs = [s.strip() for s in o if s.strip() != ""]
            self.observacao_recebida()


    # <summary>
    # No observations received
    # </summary>
    def GetObservationsClean(self):
        with self.lock:
            self.obs = []
            self.observacao_recebida()

    def observacao_recebida(self):
        self.obs_recebida = True
        self.obs_nova = True
        if self.espera == "observacao":
            self.espera = "livre"

    def tipos_obs(self):
        return {s.split("#")[0].lower() for s in self.obs}

    def distancia_inimigo(self):
        for s in self.obs:
            if s.lower().startswith("enemy#"):
                try:
                    return int(s.split("#")[1])
                except ValueError:
                    return 10
        return None

    def pos(self):
        return (self.player.x, self.player.y)


    # <summary>
    # Get Decision
    # </summary>
    # <returns>command string to new decision</returns>
    def GetDecision(self) -> str:
        with self.lock:
            if self.state != "game":
                if self.state == "dead" and not self.morto_avisado:
                    self.morto_avisado = True
                    log.info("Agente morto: nenhuma acao sera enviada ate a proxima partida.")
                    self.imprimir_resumo("agente morto")
                return ""

            if not (self.status_recebido and self.obs_recebida):
                return ""

            if self.acao_pendente != "":
                if self.espera != "livre":
                    if time.time() - self.inicio_espera < TEMPO_MAX_ESPERA:
                        return ""
                    # sem confirmacao: descarta as observacoes atuais e espera novas
                    log.warning("  Sem confirmacao de '%s' (etapa %s); aguardando novas observacoes",
                                self.acao_pendente, self.espera)
                    self.espera = "livre"
                    self.status_recebido = False
                    self.obs_recebida = False
                    self.obs_nova = False
                    self.concluir_acao(confirmada=False)
                    return ""
                self.concluir_acao(confirmada=True)

            tipos = self.tipos_obs()
            if self.obs_nova:
                self.mapa.registrar_celula(self.pos(), tipos)
                self.atualizar_waypoints(tipos)
                distancia = self.distancia_inimigo()
                if distancia is not None:
                    dx, dy = DESLOCAMENTO[self.dir]
                    self.mapa.registrar_inimigo((self.player.x + dx * distancia, self.player.y + dy * distancia))
                self.obs_nova = False

            acao = self.decidir(tipos)
            if acao != "":
                self.iniciar_acao(acao)
            return acao

    # ------------------------------------------------------------------
    # Envio e confirmacao das acoes
    # ------------------------------------------------------------------

    def iniciar_acao(self, acao):
        self.acao_pendente = acao
        self.antes = (self.pos(), self.dir, self.score, self.energy)
        self.espera = "status"
        self.inicio_espera = time.time()
        self.hit_desde_acao = False
        self.estatisticas["acoes"] += 1

        self.celula_alvo = None
        if acao in ("andar", "andar_re"):
            sinal = 1 if acao == "andar" else -1
            dx, dy = DESLOCAMENTO[self.dir]
            self.celula_alvo = (self.player.x + sinal * dx, self.player.y + sinal * dy)
        if acao == "atacar":
            self.estatisticas["tiros"] += 1
            self.tiros_sem_acerto += 1

        log.info("[%-11s] ACAO %-14s pos=%s dir=%-5s energia=%3d score=%5d obs=%s",
                 self.estado_fsm, acao, self.pos(), self.dir, self.energy, self.score, self.obs)

        if self.estatisticas["acoes"] % 100 == 0:
            self.imprimir_resumo("parcial")

    def concluir_acao(self, confirmada):
        acao = self.acao_pendente
        pos_antes, _, score_antes, _ = self.antes
        self.acao_pendente = ""
        if not confirmada:
            return

        tipos = self.tipos_obs()
        log.info("  resultado: pos=%s dir=%s score=%d (%+d) energia=%d obs=%s",
                 self.pos(), self.dir, self.score, self.score - score_antes, self.energy, self.obs)

        if acao in ("andar", "andar_re"):
            if self.pos() == pos_antes:
                if "blocked" in tipos:
                    self.estatisticas["bloqueios"] += 1
                    if self.estado_fsm == "FUGINDO":
                        self.lateral_falhou = True
                    if "steps" in tipos:
                        self.mapa.marcar_bloqueio_temporario(self.celula_alvo)
                    else:
                        self.mapa.marcar_parede(self.celula_alvo)
            else:
                distancia = abs(self.player.x - pos_antes[0]) + abs(self.player.y - pos_antes[1])
                if distancia > 1:
                    self.estatisticas["teleportes"] += 1
                    self.mapa.marcar_teleporte(self.celula_alvo)
                    self.alvo = None
                    log.info("  TELETRANSPORTE: %s -> %s", self.celula_alvo, self.pos())
                self.historico.append(self.pos())
                if self.estado_fsm == "FUGINDO":
                    self.instante_mov_fuga = time.time()

        if acao.startswith("pegar"):
            self.estatisticas["pegar"] += 1

    # ------------------------------------------------------------------
    # Maquina de estados
    # ------------------------------------------------------------------

    def decidir(self, tipos):
        novo, motivo = self.proximo_estado(tipos)
        if novo != self.estado_fsm:
            self.mudar_estado(novo, motivo)

        acao = self.acoes_por_estado[self.estado_fsm](tipos)
        if acao == "":
            if not self.ocioso_avisado:
                log.info("[%s] sem acao segura disponivel; aguardando", self.estado_fsm)
                self.ocioso_avisado = True
        else:
            self.ocioso_avisado = False
        return acao

    def mudar_estado(self, novo, motivo):
        log.info("TRANSICAO %s -> %s (%s)", self.estado_fsm, novo, motivo)
        self.estado_fsm = novo
        if novo in ("FUGINDO", "ALERTA", "ATACANDO"):
            self.historico.clear()         # movimentos de fuga/varredura nao contam como ciclo
        if novo == "FUGINDO":
            self.passos_fuga = 0
            self.lateral_falhou = False
        elif novo == "ALERTA":
            self.giros_varredura = 0
        elif novo == "DESTRAVANDO":
            self.estatisticas["loops"] += 1
            self.passos_destravando = PASSOS_DESTRAVANDO
            if self.alvo is not None:
                self.alvos_ignorados[self.alvo] = time.time()
            self.alvo = None
            self.historico.clear()

    def proximo_estado(self, tipos):
        """Transicoes em ordem de prioridade: sobrevivencia > coleta > cautela > energia > exploracao."""
        pos = self.pos()
        sob_fogo = time.time() - self.ultimo_dano < TEMPO_SOB_FOGO
        inimigo = self.distancia_inimigo()

        if inimigo is not None and self.vale_atacar(sob_fogo):
            return "ATACANDO", "inimigo a %d passos na mira" % inimigo
        if sob_fogo:
            return "FUGINDO", "recebeu dano"
        if inimigo is not None:
            return "FUGINDO", "inimigo na mira sem condicao segura de combate"
        if self.estado_fsm == "FUGINDO" and self.passos_fuga < PASSOS_FUGA:
            return "FUGINDO", "completando a fuga"
        if "steps" in tipos and self.energy < ENERGIA_MIN_ATAQUE:
            return "FUGINDO", "inimigo proximo com pouca energia"

        if self.vale_pegar(tipos, pos):
            return "COLETANDO", "item na posicao atual"

        if "steps" in tipos and self.celula_varrida != pos:
            return "ALERTA", "passos de inimigo proximos"

        powerups = self.mapa.powerups_conhecidos()
        if self.energy <= ENERGIA_BUSCAR_POWERUP:
            self.recuperando_energia = True
        if self.energy >= ENERGIA_RECUPERADA or not powerups:
            self.recuperando_energia = False
        if self.recuperando_energia:
            return "RECUPERANDO", "energia %d" % self.energy

        if self.estado_fsm == "DESTRAVANDO" and self.passos_destravando > 0:
            return "DESTRAVANDO", "saindo do ciclo"
        if self.em_ciclo():
            return "DESTRAVANDO", "movimento repetitivo detectado"

        return "EXPLORANDO", "nenhuma condicao prioritaria"

    def vale_atacar(self, sob_fogo):
        if time.time() < self.sem_atirar_ate:
            return False
        if self.tiros_sem_acerto >= TIROS_SEM_ACERTO:
            log.info("  %d tiros sem acerto: pausa nos ataques", self.tiros_sem_acerto)
            self.tiros_sem_acerto = 0
            self.sem_atirar_ate = time.time() + PAUSA_APOS_DESISTIR
            return False
        if sob_fogo:
            return self.energy >= ENERGIA_DUELO
        return self.energy >= ENERGIA_MIN_ATAQUE

    def vale_pegar(self, tipos, pos):
        ultima = self.tentativas_pegar.get(pos)
        if ultima is not None and time.time() - ultima < TEMPO_NOVA_TENTATIVA:
            return False
        if "bluelight" in tipos or "weaklight" in tipos:
            return True
        if "redlight" in tipos:
            return self.energy <= ENERGIA_PEGAR_POWERUP
        return False

    def em_ciclo(self):
        return (len(self.historico) == JANELA_LOOP and
                len(set(self.historico)) <= CELULAS_DISTINTAS_LOOP)

    # ------------------------------------------------------------------
    # Acoes de cada estado
    # ------------------------------------------------------------------

    def acao_coletar(self, tipos):
        self.tentativas_pegar[self.pos()] = time.time()
        if "bluelight" in tipos:
            return "pegar_ouro"
        if "redlight" in tipos:
            return "pegar_powerup"
        return "pegar_anel"           # weakLight: item indefinido, vale tentar uma vez

    def acao_atacar(self, tipos):
        return "atacar"

    def acao_fugir(self, tipos):
        """Sai da linha de tiro com o menor numero de acoes: andar ou re para celula segura.
        Se o inimigo esta a frente, andar/re mantem o agente na linha dele: vira para o lado."""
        p = self.pos()
        dx, dy = DESLOCAMENTO[self.dir]
        frente = (p[0] + dx, p[1] + dy)
        tras = (p[0] - dx, p[1] - dy)
        inimigo_a_frente = self.distancia_inimigo() is not None
        self.passos_fuga += 1

        # ja saiu da zona de perigo conhecida e nao levou dano depois disso: espera parado
        # (nao custa pontos) em vez de continuar andando para areas desconhecidas
        if (self.instante_mov_fuga > self.ultimo_dano and not inimigo_a_frente
                and not self.mapa.perigosa(p)):
            return ""

        # a saida lateral bateu em parede: segue pela linha de tiro para sair do alcance,
        # no mesmo sentido em que ja vinha fugindo (do dano anterior para o mais novo)
        sentido = self.sentido_da_fuga()
        if self.lateral_falhou and sentido is not None:
            i = DIRECOES.index(self.dir)
            if self.dir == sentido and self.mapa.pode_entrar(frente, evitar_perigo=False):
                return "andar"
            if DIRECOES[(i + 2) % 4] == sentido and self.mapa.pode_entrar(tras, evitar_perigo=False):
                return "andar_re"
            if DIRECOES[(i + 1) % 4] == sentido:
                return "virar_direita"
            if DIRECOES[(i - 1) % 4] == sentido:
                return "virar_esquerda"

        i = DIRECOES.index(self.dir)
        laterais = [("virar_direita", DIRECOES[(i + 1) % 4]), ("virar_esquerda", DIRECOES[(i - 1) % 4])]

        # primeiro tenta celulas fora das zonas de tiro conhecidas; depois so as livres de poco
        for evitar_perigo in (True, False):
            if not inimigo_a_frente:
                if self.mapa.pode_entrar(frente, evitar_perigo=evitar_perigo):
                    return "andar"
                if self.mapa.pode_entrar(tras, evitar_perigo=evitar_perigo):
                    return "andar_re"
            for giro, nova in laterais:
                lx, ly = DESLOCAMENTO[nova]
                if self.mapa.pode_entrar((p[0] + lx, p[1] + ly), evitar_perigo=evitar_perigo):
                    return giro

        if self.mapa.segura(tras):        # inimigo a frente e nenhuma lateral livre: recua
            return "andar_re"
        return ""

    def sentido_da_fuga(self):
        linha = self.mapa.linha_de_tiro_recente()
        if linha is None:
            return None
        a, b = linha
        if a[1] == b[1]:
            return "east" if b[0] > a[0] else "west"
        return "south" if b[1] > a[1] else "north"

    def acao_alerta(self, tipos):
        """Varredura: gira ate 3 vezes procurando o inimigo com o sensor de mira."""
        if self.giros_varredura < 3:
            self.giros_varredura += 1
            return "virar_direita"
        self.celula_varrida = self.pos()
        log.info("  varredura concluida sem inimigo na mira")
        return self.acao_explorar(tipos)

    def acao_recuperar(self, tipos):
        powerups = set(self.mapa.powerups_conhecidos())
        acoes, destino = self.mapa.planejar(self.pos(), self.dir, lambda p: p in powerups)
        if acoes is None:
            acoes, destino = self.mapa.planejar(self.pos(), self.dir, lambda p: p in powerups,
                                                evitar_perigo=False)
        if acoes is None:
            return self.acao_explorar(tipos)
        return acoes[0]

    def acao_destravar(self, tipos):
        self.passos_destravando -= 1
        return self.acao_explorar(tipos)

    def acao_explorar(self, tipos):
        agora = time.time()
        ignorados = {p for p, t in self.alvos_ignorados.items() if agora - t < TEMPO_IGNORAR_ALVO}

        # mantem o alvo atual enquanto ele continuar valido (evita trocar de ideia a cada passo)
        if self.alvo is not None and (self.alvo in ignorados or not self.mapa.fronteira(self.alvo, True)):
            self.alvo = None

        if USAR_WAYPOINTS:
            acao = self.explorar_com_waypoints(ignorados)
            if acao != "":
                return acao

        # ordem de cautela: (aceitar teletransporte incerto, evitar zonas de tiro)
        for aceitar_teleporte, evitar_perigo in ((False, True), (True, True), (False, False)):
            if self.alvo is not None:
                acoes, destino = self.mapa.planejar(self.pos(), self.dir, lambda p: p == self.alvo,
                                                    aceitar_teleporte, evitar_perigo)
                if acoes:
                    return acoes[0]

            acoes, destino = self.mapa.planejar(
                self.pos(), self.dir,
                lambda p: p not in ignorados and self.mapa.fronteira(p, aceitar_teleporte),
                aceitar_teleporte, evitar_perigo)
            if acoes:
                if destino != self.alvo and (len(acoes) > 3 or aceitar_teleporte):
                    log.info("  novo alvo de exploracao: %s (%d acoes)%s", destino, len(acoes),
                             " [aceitando teletransporte incerto]" if aceitar_teleporte else "")
                self.alvo = destino
                return acoes[0]
        return ""

    # ------------------------------------------------------------------
    # Memoria de tesouros entre partidas (waypoints)
    # ------------------------------------------------------------------

    def atualizar_waypoints(self, tipos):
        pos = self.pos()
        tem_tesouro = "bluelight" in tipos or "weaklight" in tipos
        era_waypoint = pos in self.tesouros_historicos and pos not in self.waypoints_descartados

        if tem_tesouro and pos not in self.tesouros_historicos:
            self.tesouros_historicos.add(pos)
            log.info("  MEMORIA: tesouro registrado em %s (%d na memoria)", pos, len(self.tesouros_historicos))

        if pos in self.tesouros_historicos:
            self.waypoints_descartados.add(pos)   # ja visitado nesta partida: nao e mais alvo
        if era_waypoint:
            if tem_tesouro:
                self.estatisticas["waypoints_com_item"] += 1
                log.info("  WAYPOINT %s: item disponivel", pos)
            else:
                self.estatisticas["waypoints_vazios"] += 1
                log.info("  WAYPOINT %s: vazio, descartado nesta partida", pos)

    def explorar_com_waypoints(self, ignorados):
        """Waypoints so definem PARA ONDE ir. O caminho continua sendo planejado pela BFS
        apenas por celulas provadas seguras nesta partida."""
        ativos = self.tesouros_historicos - self.waypoints_descartados
        if not ativos:
            return ""

        # 1) algum waypoint ja tem caminho seguro: vai direto ao mais proximo
        acoes, destino = self.mapa.planejar(self.pos(), self.dir, lambda p: p in ativos)
        if acoes:
            if destino != self.waypoint_atual:
                log.info("  indo ao waypoint %s (%d acoes)", destino, len(acoes))
                self.waypoint_atual = destino
            return acoes[0]

        # 2) sem caminho seguro ainda: explora a fronteira que mais aproxima de um waypoint
        melhor = None
        for celula, (custo, primeira) in self.mapa.alcancaveis(self.pos(), self.dir).items():
            if celula in ignorados or not self.mapa.fronteira(celula):
                continue
            valor = custo + min(abs(celula[0] - w[0]) + abs(celula[1] - w[1]) for w in ativos)
            if melhor is None or valor < melhor[0]:
                melhor = (valor, celula, primeira)
        if melhor is not None:
            self.alvo = melhor[1]
            return melhor[2]
        return ""        # nenhum caminho seguro: segue a exploracao normal

    def imprimir_resumo(self, motivo):
        log.info("===== RESUMO (%s) score=%d energia=%d =====", motivo, self.score, self.energy)
        log.info("  %s", self.estatisticas)
        log.info("  variacoes de score por acerto: %s", self.variacoes_acerto)
        log.info("  mapa: %s", self.mapa.resumo())
        log.info("  tesouros na memoria historica: %d %s", len(self.tesouros_historicos),
                 sorted(self.tesouros_historicos))
