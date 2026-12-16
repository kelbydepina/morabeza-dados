"""Lab 9 · Modelo de abandono de clientes da Morabeza.

Pergunta: a 1 de abril de 2025, que clientes vão deixar de comprar nos 3 meses seguintes?
  - variáveis: SÓ com vendas ANTES de 1 de abril (o passado)
  - alvo:      comprou ou não entre 1 de abril e 30 de junho (o futuro)

Testa com:   pytest tests/test_modelo_lab9.py -v
"""
import joblib
import pandas as pd
from sklearn.compose import ColumnTransformer
from sklearn.ensemble import RandomForestClassifier
from sklearn.linear_model import LogisticRegression
from sklearn.metrics import accuracy_score, f1_score, precision_score, recall_score, roc_auc_score
from sklearn.model_selection import cross_val_score, train_test_split
from sklearn.pipeline import Pipeline
from sklearn.preprocessing import OneHotEncoder, StandardScaler
from sklearn.tree import DecisionTreeClassifier

DATA_CORTE = "2025-04-01"   # o "hoje" do modelo
DATA_FIM = "2025-07-01"     # até quando olhamos para o futuro
NUMERICAS = ["dias_sem_comprar", "compras_90d", "valor_90d", "antiguidade"]
CATEGORICAS = ["tipo"]
PASTA = "data/lab9"


# ------------------------------------------------------------- (VÊM PRONTAS)
def ler_dados(pasta=PASTA):
    """(VEM PRONTA) Vendas do 1.º semestre de 2025 (já limpas) e clientes."""
    vendas = pd.read_csv(f"{pasta}/vendas_s1_2025_limpas.csv", parse_dates=["data"])
    clientes = pd.read_csv(f"{pasta}/clientes.csv")
    return vendas, clientes


def compras_ultimos_90d(passado, corte):
    """(VEM PRONTA) Número de compras de cada cliente nos 90 dias antes do corte."""
    recentes = passado[passado["data"] >= corte - pd.Timedelta(days=90)]
    return recentes.groupby("cliente_id").size()


def antiguidade(clientes, corte):
    """(VEM PRONTA) Dias desde o registo do cliente até ao corte."""
    return (corte - pd.to_datetime(clientes["data_registo"])).dt.days


def preprocessador():
    """(VEM PRONTA) Escala as numéricas e transforma o tipo em colunas 0/1."""
    return ColumnTransformer([
        ("num", StandardScaler(), NUMERICAS),
        ("cat", OneHotEncoder(handle_unknown="ignore"), CATEGORICAS),
    ])


# ------------------------------------------------------------- 1. variaveis
def variaveis(vendas, clientes, data_corte=DATA_CORTE):
    """Uma linha por cliente (índice cliente_id), com as colunas NUMERICAS + CATEGORICAS.
    Usa SÓ as vendas ANTES da data de corte (senão há fuga de informação).
      dias_sem_comprar: dias entre a última compra e o corte (180 se nunca comprou)
      compras_90d:      (pronta) compras_ultimos_90d(passado, corte), 0 se não comprou
      valor_90d:        soma de quantidade × preco_unitario nos 90 dias antes do corte, 0 se não comprou
      antiguidade:      (pronta) antiguidade(clientes, corte)
      tipo:             vem da tabela clientes
    """
    corte = pd.Timestamp(data_corte)
    passado = vendas[vendas["data"] < corte]
    x = clientes.set_index("cliente_id")[["tipo"]].copy()
    ultima = passado.groupby("cliente_id")["data"].max()
    x["dias_sem_comprar"] = (corte - ultima).dt.days
    x["dias_sem_comprar"] = x["dias_sem_comprar"].fillna(180)
    x["compras_90d"] = compras_ultimos_90d(passado, corte)
    x["compras_90d"] = x["compras_90d"].fillna(0)
    recentes = passado[passado["data"] >= corte - pd.Timedelta(days=90)]
    valor = recentes["quantidade"] * recentes["preco_unitario"]
    x["valor_90d"] = valor.groupby(recentes["cliente_id"]).sum()
    x["valor_90d"] = x["valor_90d"].fillna(0)
    x["antiguidade"] = antiguidade(clientes, corte).values
    return x[NUMERICAS + CATEGORICAS]


# ------------------------------------------------------------- 2. alvo
def alvo(vendas, clientes, data_corte=DATA_CORTE, data_fim=DATA_FIM):
    """Série com índice cliente_id e nome "abandono":
      1 se o cliente NÃO comprou entre data_corte e data_fim; 0 se comprou.
    """
    futuro = vendas[(vendas["data"] >= data_corte) & (vendas["data"] < data_fim)]
    compraram = set(futuro["cliente_id"])
    ids = clientes["cliente_id"]
    return pd.Series([0 if c in compraram else 1 for c in ids], index=ids, name="abandono")


# ------------------------------------------------------------- 3. dividir
def dividir(x, y):
    """Treino 75% e teste 25%, com stratify=y e random_state=42.
    Devolve x_treino, x_teste, y_treino, y_teste.
    """
    return train_test_split(x, y, test_size=0.25, stratify=y, random_state=42)


# ------------------------------------------------------------- 4. criar_modelos
def criar_modelos():
     """Três modelos, cada um num Pipeline com o pré-processamento."""
     return {
        "logistica": Pipeline([
            ("prep", preprocessador()),
            ("modelo", LogisticRegression(max_iter=1000, class_weight="balanced")),
        ]),
        "arvore": Pipeline([
            ("prep", preprocessador()),
            ("modelo", DecisionTreeClassifier(max_depth=3, class_weight="balanced", random_state=42)),
        ]),
        "floresta": Pipeline([
            ("prep", preprocessador()),
            ("modelo", RandomForestClassifier(n_estimators=200, min_samples_leaf=5,
                                              class_weight="balanced", random_state=42)),
        ]),
    }


# ------------------------------------------------------------- 5. avaliar
def avaliar(modelo, x_teste, y_teste):
    """Dicionário com 5 métricas, arredondadas a 3 casas:
      exatidao, precisao, sensibilidade, f1, auc
    (a auc usa as probabilidades: modelo.predict_proba(x_teste)[:, 1])
    """
    
    previsto = modelo.predict(x_teste)
    prob = modelo.predict_proba(x_teste)[:, 1]
    return {
        "exatidao": round(accuracy_score(y_teste, previsto), 3),
        "precisao": round(precision_score(y_teste, previsto, zero_division=0), 3),
        "sensibilidade": round(recall_score(y_teste, previsto), 3),
        "f1": round(f1_score(y_teste, previsto), 3),
        "auc": round(roc_auc_score(y_teste, prob), 3),
    }

# ------------------------------------------------------------- 6. validacao_cruzada
def validacao_cruzada(modelo, x, y):
    """Média da AUC em validação cruzada com 5 partes (cv=5), arredondada a 3 casas."""
    notas = cross_val_score(modelo, x, y, cv=5, scoring="roc_auc")
    return round(notas.mean(), 3)


# ------------------------------------------------------------- 7. guardar e carregar
def guardar(modelo, caminho):
    """Guarda o modelo num ficheiro com joblib."""
    joblib.dump(modelo, caminho)


def carregar(caminho):
    """Lê o modelo guardado e devolve-o."""
    return joblib.load(caminho)