
import unittest
import tempfile
import subprocess
import threading
from pathlib import Path
from unittest.mock import patch
import astro_agent


class TestAstroAgent(unittest.TestCase):

    def test_limitation_missions(self):
        astro_agent.RATE_EVENTS.clear()
        ip = "127.0.0.99"
        self.assertTrue(astro_agent.rate_allowed(ip))
        self.assertTrue(astro_agent.rate_allowed(ip))
        self.assertTrue(astro_agent.rate_allowed(ip))
        self.assertFalse(astro_agent.rate_allowed(ip))
        astro_agent.RATE_EVENTS.clear()

    def test_fichiers_autorises(self):
        files = astro_agent.allowed_files()
        self.assertIsInstance(files, dict)
        self.assertNotIn("astro_agent.py", files)
        self.assertNotIn("test_cloudflare.py", files)
        for name, path in files.items():
            self.assertEqual(path.suffix, ".py")
            self.assertTrue(path.is_file())
            self.assertFalse(path.is_symlink())

    def test_collecte_contexte(self):
        context = astro_agent.collect_context()
        self.assertIsInstance(context, dict)
        total = 0
        for name, content in context.items():
            self.assertIsInstance(name, str)
            self.assertIsInstance(content, str)
            self.assertLessEqual(len(content), 40000)
            total += len(content)
        self.assertLessEqual(total, 120000)

    def test_limites_configurees(self):
        self.assertEqual(astro_agent.RATE_LIMIT, 3)
        self.assertEqual(astro_agent.RATE_WINDOW, 600)
        self.assertEqual(astro_agent.MAX_BODY, 20000)

    def test_verrouillage_present(self):
        self.assertTrue(astro_agent.MISSION_LOCK.acquire(blocking=False))
        astro_agent.MISSION_LOCK.release()

    def creer_projet_temporaire(self, dossier):
        project = Path(dossier)
        subprocess.run(["git", "init", "-q"], cwd=project, check=True)
        fichier = project / "sample.py"
        fichier.write_text("VALUE = 1\n", encoding="utf-8")
        return project, fichier

    def test_modification_et_sauvegarde_reelles(self):
        with tempfile.TemporaryDirectory() as dossier:
            project, fichier = self.creer_projet_temporaire(dossier)
            backups = project / "backups"

            with patch.object(astro_agent, "ROOT", project), \
                 patch.object(astro_agent, "BACKUPS", backups), \
                 patch.object(astro_agent, "LOCK", threading.Lock()):

                result = astro_agent.apply_changes([
                    {"path": "sample.py", "content": "VALUE = 2\n"}
                ])

                self.assertEqual(fichier.read_text(), "VALUE = 2\n")
                self.assertTrue(result[0])
                self.assertTrue((project / result[0][0]).is_file())

    def test_retour_arriere_apres_echec(self):
        with tempfile.TemporaryDirectory() as dossier:
            project, fichier = self.creer_projet_temporaire(dossier)
            backups = project / "backups"
            original = "VALUE = 1\n"

            with patch.object(astro_agent, "ROOT", project), \
                 patch.object(astro_agent, "BACKUPS", backups), \
                 patch.object(astro_agent, "LOCK", threading.Lock()), \
                 patch.object(
                     astro_agent, "validate_project",
                     side_effect=RuntimeError("Echec volontaire du test")
                 ):

                with self.assertRaises(RuntimeError):
                    astro_agent.apply_changes([
                        {"path": "sample.py", "content": "VALUE = 999\n"}
                    ])

                self.assertEqual(fichier.read_text(), original)

    def test_refus_chemin_interdit(self):
        with self.assertRaises(RuntimeError):
            astro_agent.apply_changes([
                {"path": "../fichier.py", "content": "VALUE = 1\n"}
            ])


if __name__ == "__main__":
    unittest.main()
