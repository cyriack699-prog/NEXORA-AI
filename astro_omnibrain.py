import ast
import os
import json
import sqlite3
import logging
from pathlib import Path
from decimal import Decimal, getcontext
from contextlib import contextmanager
from datetime import datetime, timezone

from astro_core import generer_texte

getcontext().prec = 80

BASE = Path(__file__).resolve().parent
DATA = BASE / "astro_data"
DATA.mkdir(exist_ok=True)
DB = DATA / "omnibrain.db"

logging.basicConfig(level=logging.INFO)
logger = logging.getLogger("ASTRO_OMNIBRAIN")


@contextmanager
def database():
    conn = sqlite3.connect(DB, timeout=20)
    conn.row_factory = sqlite3.Row
    try:
        yield conn
        conn.commit()
    except Exception:
        conn.rollback()
        raise
    finally:
        conn.close()


class AstroMemory:
    def __init__(self):
        with database() as db:
            db.execute("""
                CREATE TABLE IF NOT EXISTS memories (
                    id INTEGER PRIMARY KEY AUTOINCREMENT,
                    category TEXT NOT NULL,
                    content TEXT NOT NULL,
                    created_at TEXT NOT NULL
                )
            """)
            db.execute("""
                CREATE TABLE IF NOT EXISTS metrics (
                    id INTEGER PRIMARY KEY AUTOINCREMENT,
                    operation TEXT,
                    duration REAL,
                    success INTEGER,
                    created_at TEXT
                )
            """)
            db.execute("""
                CREATE TABLE IF NOT EXISTS feedback (
                    id INTEGER PRIMARY KEY AUTOINCREMENT,
                    content TEXT,
                    rating INTEGER,
                    created_at TEXT
                )
            """)

    def remember(self, content, category="general"):
        if not isinstance(content, str) or not content.strip():
            raise ValueError("Mémoire vide.")
        with database() as db:
            db.execute(
                "INSERT INTO memories(category,content,created_at) VALUES(?,?,?)",
                (category[:80], content[:10000],
                 datetime.now(timezone.utc).isoformat())
            )
        return "Mémoire enregistrée."

    def recall(self, query="", limit=10):
        with database() as db:
            if query.strip():
                words = [w for w in query.split() if len(w) > 2][:8]
                if not words:
                    rows = db.execute(
                        "SELECT * FROM memories ORDER BY id DESC LIMIT ?",
                        (limit,)
                    ).fetchall()
                else:
                    conditions = " OR ".join(
                        "content LIKE ?" for _ in words
                    )
                    params = [f"%{w}%" for w in words]
                    rows = db.execute(
                        f"SELECT * FROM memories WHERE {conditions} "
                        "ORDER BY id DESC LIMIT ?",
                        (*params, limit)
                    ).fetchall()
            else:
                rows = db.execute(
                    "SELECT * FROM memories ORDER BY id DESC LIMIT ?",
                    (limit,)
                ).fetchall()
        return [dict(row) for row in rows]

    def feedback(self, content, rating=0):
        with database() as db:
            db.execute(
                "INSERT INTO feedback(content,rating,created_at) VALUES(?,?,?)",
                (str(content)[:3000], int(rating),
                 datetime.now(timezone.utc).isoformat())
            )
        return "Retour enregistré."

    def metric(self, operation, duration, success):
        with database() as db:
            db.execute(
                "INSERT INTO metrics(operation,duration,success,created_at) "
                "VALUES(?,?,?,?)",
                (operation, duration, int(success),
                 datetime.now(timezone.utc).isoformat())
            )

    def statistics(self):
        with database() as db:
            memories = db.execute(
                "SELECT COUNT(*) FROM memories"
            ).fetchone()[0]
            operations = db.execute(
                "SELECT COUNT(*) FROM metrics"
            ).fetchone()[0]
            feedbacks = db.execute(
                "SELECT COUNT(*) FROM feedback"
            ).fetchone()[0]
        return {
            "memoires": memories,
            "operations": operations,
            "retours": feedbacks
        }


class AstroCalculator:
    OPERATORS = {
        ast.Add: lambda a, b: a + b,
        ast.Sub: lambda a, b: a - b,
        ast.Mult: lambda a, b: a * b,
        ast.Div: lambda a, b: a / b,
        ast.Mod: lambda a, b: a % b,
        ast.Pow: lambda a, b: a ** b,
        ast.UAdd: lambda a: a,
        ast.USub: lambda a: -a
    }

    def evaluate_node(self, node):
        if isinstance(node, ast.Constant):
            if isinstance(node.value, bool) or not isinstance(
                node.value, (int, float)
            ):
                raise ValueError("Valeur interdite.")
            return Decimal(str(node.value))

        if isinstance(node, ast.BinOp):
            op = self.OPERATORS.get(type(node.op))
            if not op:
                raise ValueError("Opération interdite.")
            left = self.evaluate_node(node.left)
            right = self.evaluate_node(node.right)
            if isinstance(node.op, ast.Pow):
                if abs(right) > 100 or right != right.to_integral_value():
                    raise ValueError("Exposant non autorisé.")
            result = op(left, right)
            if not result.is_finite() or len(str(result)) > 10000:
                raise ValueError("Résultat trop volumineux.")
            return result

        if isinstance(node, ast.UnaryOp):
            op = self.OPERATORS.get(type(node.op))
            if not op:
                raise ValueError("Opération interdite.")
            return op(self.evaluate_node(node.operand))

        raise ValueError("Expression non autorisée.")

    def calculate(self, expression):
        if not isinstance(expression, str) or len(expression) > 500:
            raise ValueError("Expression invalide.")
        tree = ast.parse(expression, mode="eval")
        return str(self.evaluate_node(tree.body))


class AstroOmnibrain:
    def __init__(self):
        self.memory = AstroMemory()
        self.calculator = AstroCalculator()
        self.system_prompt = (
            "Tu es ASTRO, un assistant IA polyvalent, rigoureux et "
            "francophone. Tu réponds clairement, tu expliques tes limites, "
            "tu ne fabriques jamais de faits et tu privilégies les réponses "
            "utiles, précises et structurées."
        )

    def repondre(self, question, historique=None, mode="rapide"):
        if not isinstance(question, str) or not question.strip():
            return "Pose-moi une question."

        historique = historique or []
        souvenirs = self.memory.recall(question, limit=5)

        contexte = ""
        if souvenirs:
            contexte = "\nSouvenirs pertinents :\n" + "\n".join(
                "- " + item["content"] for item in souvenirs
            )

        messages = [{"role": "system", "content":
                     self.system_prompt + contexte}]

        for item in historique[-12:]:
            if isinstance(item, dict) and item.get("role") in (
                "user", "assistant"
            ):
                content = item.get("content")
                if isinstance(content, str):
                    messages.append({
                        "role": item["role"],
                        "content": content[:10000]
                    })

        messages.append({"role": "user", "content": question})

        mode_ia = "collaboratif" if mode == "collaboratif" else "rapide"
        debut = datetime.now().timestamp()
        succes = False

        try:
            resultat = generer_texte(
                messages,
                max_tokens=1200,
                temperature=0.7,
                mode=mode_ia
            )
            succes = True
            return resultat
        finally:
            self.memory.metric(
                "reponse_" + mode_ia,
                datetime.now().timestamp() - debut,
                succes
            )

    def memoriser(self, contenu, categorie="general"):
        return self.memory.remember(contenu, categorie)

    def rechercher_memoire(self, recherche=""):
        return self.memory.recall(recherche)

    def calculer(self, expression):
        return self.calculator.calculate(expression)

    def enregistrer_feedback(self, contenu, note=0):
        return self.memory.feedback(contenu, note)

    def diagnostic(self):
        return {
            "nom": "ASTRO OMNIBRAIN",
            "statut": "OPERATIONNEL",
            "base_de_donnees": str(DB),
            "statistiques": self.memory.statistics(),
            "moteur_texte": "astro_core.generer_texte"
        }


astro = AstroOmnibrain()

def astro_repondre(question, historique=None, mode="rapide"):
    return astro.repondre(question, historique, mode)

def astro_calculer(expression):
    return astro.calculer(expression)

def astro_diagnostic():
    return astro.diagnostic()


if __name__ == "__main__":
    print(json.dumps(astro.diagnostic(), ensure_ascii=False, indent=2))
    print("TEST CALCUL :", astro.calculer("(100 + 200) * 3"))
    print("TEST MEMOIRE :", astro.memoriser(
        "Test interne ASTRO OMNIBRAIN", "test"
    ))
    print("ASTRO OMNIBRAIN : TESTS LOCAUX TERMINES.")
