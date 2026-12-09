"""Mapa.py: memoria do ambiente e inferencia de seguranca do agente.

Cada celula comeca SEM INFORMACAO. Ela so e considerada livre de poco (ou de
teletransporte) quando isso foi provado por uma observacao:
  - o agente ja esteve nela e nao caiu/nao foi teletransportado; ou
  - o agente esteve numa celula vizinha e NAO sentiu brisa (ou flash) ali.
Ausencia de informacao nunca e tratada como seguranca.
"""

import time
from collections import deque

LARGURA = 59
ALTURA = 34

DIRECOES = ["north", "east", "south", "west"]
DESLOCAMENTO = {"north": (0, -1), "east": (1, 0), "south": (0, 1), "west": (-1, 0)}

TEMPO_BLOQUEIO_TEMPORARIO = 15.0   # segundos que um "blocked" com inimigo perto bloqueia a celula
TEMPO_PERIGO_DANO = 30.0           # segundos que a celula onde o agente levou dano e evitada
TEMPO_PERIGO_INIMIGO = 10.0        # segundos que a posicao vista de um inimigo e considerada
ALCANCE_INIMIGO = 10               # alcance do sensor de mira (tiro vai ate bater em algo)
TEMPO_LINHA_DE_TIRO = 3.0          # dois danos em ate 3 s no mesmo eixo indicam a linha do atirador


def vizinhos(pos):
    x, y = pos
    return [(x, y - 1), (x + 1, y), (x, y + 1), (x - 1, y)]


def dentro_do_mapa(pos):
    return 0 <= pos[0] < LARGURA and 0 <= pos[1] < ALTURA


class Mapa:

    def __init__(self):
        self.visitas = {}             # pos -> numero de vezes que o agente esteve ali
        self.paredes = set()
        self.bloqueio_temporario = {}  # pos -> instante (provavel inimigo no caminho)

        self.sem_poco = set()         # provado: nao ha poco
        self.sem_teleporte = set()    # provado: nao ha teletransporte
        self.celulas_brisa = set()    # celulas onde o agente sentiu brisa
        self.celulas_flash = set()    # celulas onde o agente viu flash
        self.pocos = set()            # deduzido com certeza
        self.teleportes = set()       # deduzido com certeza (ou o agente foi teletransportado)

        self.itens = {}               # pos -> tipo da luz vista ("bluelight", "redlight", "weaklight")

        self.danos = {}               # pos -> instante em que o agente foi atingido ali
        self.linhas_de_tiro = []      # (celula1, celula2, instante): dois danos no mesmo eixo
        self.inimigos = {}            # pos -> instante em que um inimigo foi visto ali

    # ------------------------------------------------------------------
    # Atualizacao a partir das observacoes
    # ------------------------------------------------------------------

    def registrar_celula(self, pos, tipos_obs):
        """Registra o que foi observado na celula atual (observacao ja confirmada como atual)."""
        self.visitas[pos] = self.visitas.get(pos, 0) + 1
        self.sem_poco.add(pos)
        self.sem_teleporte.add(pos)

        if "breeze" in tipos_obs:
            self.celulas_brisa.add(pos)
        else:
            for v in vizinhos(pos):
                self.sem_poco.add(v)

        if "flash" in tipos_obs:
            self.celulas_flash.add(pos)
        else:
            for v in vizinhos(pos):
                self.sem_teleporte.add(v)

        luz = None
        for tipo in ("bluelight", "redlight", "weaklight"):
            if tipo in tipos_obs:
                luz = tipo
        if luz:
            self.itens[pos] = luz
        elif pos in self.itens:
            del self.itens[pos]       # o item sumiu (foi pego por alguem)

        self.inferir()

    def marcar_parede(self, pos):
        self.paredes.add(pos)
        self.inferir()

    def marcar_bloqueio_temporario(self, pos):
        self.bloqueio_temporario[pos] = time.time()

    def marcar_teleporte(self, pos):
        self.teleportes.add(pos)

    def registrar_dano(self, pos):
        """Se o agente ja tinha levado dano recentemente em outra celula do mesmo eixo,
        o atirador esta nesse eixo: a linha inteira vira zona de perigo."""
        agora = time.time()
        for anterior, instante in self.danos.items():
            mesmo_eixo = anterior[0] == pos[0] or anterior[1] == pos[1]
            if anterior != pos and mesmo_eixo and agora - instante < TEMPO_LINHA_DE_TIRO:
                self.linhas_de_tiro.append((anterior, pos, agora))
        self.danos[pos] = agora

    def registrar_inimigo(self, pos):
        self.inimigos[pos] = time.time()

    def inferir(self):
        """Se uma celula com brisa tem um unico vizinho que pode ser poco, esse vizinho e o poco.
        O mesmo raciocinio vale para flash e teletransporte."""
        for b in self.celulas_brisa:
            candidatos = [v for v in vizinhos(b) if self.pode_ser_poco(v)]
            if len(candidatos) == 1:
                self.pocos.add(candidatos[0])
        for f in self.celulas_flash:
            candidatos = [v for v in vizinhos(f) if self.pode_ser_teleporte(v)]
            if len(candidatos) == 1:
                self.teleportes.add(candidatos[0])

    def pode_ser_poco(self, pos):
        return dentro_do_mapa(pos) and pos not in self.paredes and pos not in self.sem_poco

    def pode_ser_teleporte(self, pos):
        return dentro_do_mapa(pos) and pos not in self.paredes and pos not in self.sem_teleporte

    # ------------------------------------------------------------------
    # Consultas
    # ------------------------------------------------------------------

    def bloqueada(self, pos):
        if not dentro_do_mapa(pos) or pos in self.paredes:
            return True
        instante = self.bloqueio_temporario.get(pos)
        return instante is not None and time.time() - instante < TEMPO_BLOQUEIO_TEMPORARIO

    def segura(self, pos, aceitar_teleporte_incerto=False):
        """Celula em que o agente pode entrar.
        Poco: exige prova de que nao ha. Teletransporte: exige prova, a menos que o
        agente esteja sem alternativas (teletransporte nao mata, poco sim)."""
        if self.bloqueada(pos) or pos in self.pocos or pos in self.teleportes:
            return False
        if pos not in self.sem_poco:
            return False
        if pos not in self.sem_teleporte and not aceitar_teleporte_incerto:
            return False
        return True

    def perigosa(self, pos):
        """Celula onde o agente levou dano recentemente ou na linha de tiro de um inimigo visto."""
        agora = time.time()
        instante = self.danos.get(pos)
        if instante is not None and agora - instante < TEMPO_PERIGO_DANO:
            return True
        for inimigo, instante in self.inimigos.items():
            if agora - instante < TEMPO_PERIGO_INIMIGO and self.na_linha_de_tiro(inimigo, pos):
                return True
        for a, b, instante in self.linhas_de_tiro:
            if agora - instante < TEMPO_PERIGO_DANO:
                if a[1] == b[1] == pos[1] and abs(pos[0] - a[0]) <= ALCANCE_INIMIGO:
                    return True
                if a[0] == b[0] == pos[0] and abs(pos[1] - a[1]) <= ALCANCE_INIMIGO:
                    return True
        return False

    def linha_de_tiro_recente(self):
        """Ultima linha de tiro inferida (celula do dano anterior, celula do dano mais novo)."""
        if self.linhas_de_tiro and time.time() - self.linhas_de_tiro[-1][2] < TEMPO_PERIGO_DANO:
            return self.linhas_de_tiro[-1][0], self.linhas_de_tiro[-1][1]
        return None

    def na_linha_de_tiro(self, origem, alvo):
        if origem[0] != alvo[0] and origem[1] != alvo[1]:
            return False
        distancia = abs(origem[0] - alvo[0]) + abs(origem[1] - alvo[1])
        if distancia > ALCANCE_INIMIGO:
            return False
        dx = (alvo[0] > origem[0]) - (alvo[0] < origem[0])
        dy = (alvo[1] > origem[1]) - (alvo[1] < origem[1])
        p = origem
        for _ in range(distancia - 1):
            p = (p[0] + dx, p[1] + dy)
            if p in self.paredes:
                return False
        return True

    def fronteira(self, pos, aceitar_teleporte_incerto=False):
        """Celula segura que ainda nao foi visitada."""
        return pos not in self.visitas and self.segura(pos, aceitar_teleporte_incerto)

    # ------------------------------------------------------------------
    # Busca em largura
    # ------------------------------------------------------------------

    def planejar(self, pos, direcao, objetivo, aceitar_teleporte_incerto=False, evitar_perigo=True):
        """BFS sobre estados (posicao, direcao). Cada acao (andar, re, virar) custa 1,
        entao o caminho encontrado e o de menor numero de acoes (= menor custo em pontos).
        So entra em celulas seguras e, se pedido, fora das zonas de tiro conhecidas. Retorna (lista de acoes, destino) ou (None, None)."""
        inicio = (pos, direcao)
        anterior = {inicio: None}
        fila = deque([inicio])

        while fila:
            estado = fila.popleft()
            p, d = estado
            if p != pos and objetivo(p):
                return self.reconstruir(anterior, estado), p

            for acao, prox in self.sucessores(p, d, aceitar_teleporte_incerto, evitar_perigo):
                if prox not in anterior:
                    anterior[prox] = (estado, acao)
                    fila.append(prox)
        return None, None

    def pode_entrar(self, pos, aceitar_teleporte_incerto=False, evitar_perigo=True):
        return self.segura(pos, aceitar_teleporte_incerto) and not (evitar_perigo and self.perigosa(pos))

    def alcancaveis(self, pos, direcao, aceitar_teleporte_incerto=False, evitar_perigo=True):
        """BFS completa a partir do agente: para cada celula alcancavel (so por celulas seguras),
        o menor numero de acoes e a primeira acao do caminho."""
        inicio = (pos, direcao)
        custo = {inicio: 0}
        primeira = {inicio: None}
        resultado = {}
        fila = deque([inicio])
        while fila:
            estado = fila.popleft()
            p = estado[0]
            if p != pos and p not in resultado:
                resultado[p] = (custo[estado], primeira[estado])
            for acao, prox in self.sucessores(p, estado[1], aceitar_teleporte_incerto, evitar_perigo):
                if prox not in custo:
                    custo[prox] = custo[estado] + 1
                    primeira[prox] = acao if primeira[estado] is None else primeira[estado]
                    fila.append(prox)
        return resultado

    def sucessores(self, p, d, aceitar_teleporte_incerto, evitar_perigo):
        i = DIRECOES.index(d)
        yield "virar_direita", (p, DIRECOES[(i + 1) % 4])
        yield "virar_esquerda", (p, DIRECOES[(i - 1) % 4])

        dx, dy = DESLOCAMENTO[d]
        frente = (p[0] + dx, p[1] + dy)
        tras = (p[0] - dx, p[1] - dy)
        if self.pode_entrar(frente, aceitar_teleporte_incerto, evitar_perigo):
            yield "andar", (frente, d)
        if self.pode_entrar(tras, aceitar_teleporte_incerto, evitar_perigo):
            yield "andar_re", (tras, d)

    def reconstruir(self, anterior, estado):
        acoes = []
        while anterior[estado] is not None:
            estado, acao = anterior[estado]
            acoes.append(acao)
        acoes.reverse()
        return acoes

    def powerups_conhecidos(self):
        return [p for p, tipo in self.itens.items() if tipo == "redlight"]

    def resumo(self):
        return ("visitadas=%d seguras=%d paredes=%d pocos=%d teleportes=%d itens=%s"
                % (len(self.visitas), len(self.sem_poco & self.sem_teleporte), len(self.paredes),
                   len(self.pocos), len(self.teleportes), self.itens))
