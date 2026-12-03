import unittest

import harness  # noqa: F401
from bandicoot_ai import agent, executor


class ClassifyTest(unittest.TestCase):
    def test_read_only_code_runs_without_approval(self):
        for code in ("print(molecule_name(0))",
                     "for i in range(graphics_n_molecules()):\n"
                     "    print(i, is_valid_model_molecule(i))",
                     "set_rotation_centre(1, 2, 3)",
                     "coot_apropos('refine')"):
            self.assertFalse(agent.classify(code)[0], code)

    def test_everything_else_needs_approval(self):
        for code in ("delete_residue(0, 'A', 1, '')", "import os",
                     "os.system('ls')", "save_coordinates(0, 'x.pdb')",
                     "refine_zone(0, 'A', 1, 5, '')", "open('x', 'w')",
                     "().__class__", "exec('1')",
                     "f = delete_residue\nf(0, 'A', 1, '')",
                     "getattr(coot, 'delete_residue')(0, 'A', 1, '')",
                     "mutate(0, 'A', 1, '', 'ALA')",
                     "write_pdb_file(0, 'a')", "def broken(:"):
            self.assertTrue(agent.classify(code)[0], code)


class NameCheckTest(unittest.TestCase):
    def test_invented_functions_are_caught(self):
        code = ('imol = 1\n'
                'coot.add_residue_from_library(imol, "V", 5, "U", 0)\n'
                'coot.set_active_map(3)\n'
                'coot.refine_zone(imol, "V", 5, 5, "")\n')
        missing = agent.unknown_calls(code)
        self.assertEqual(missing, ["add_residue_from_library",
                                   "set_active_map"])
        report = agent.missing_report(missing)
        self.assertIn("NOT run", report)
        self.assertIn("add_residue_from_library", report)

    def test_real_and_local_names_pass(self):
        self.assertEqual(agent.unknown_calls(
            "x = [molecule_name(i) for i in range(2)]\n"
            "def f(a):\n    return len(a)\nprint(f(x), sorted(x))"), [])
        self.assertEqual(agent.unknown_calls(
            "import os\nos.getcwd()\nmolecule_nam(0)"), ["molecule_nam"])

    def test_cheat_sheet_lists_only_existing_functions(self):
        sheet = agent.api_cheat_sheet()
        self.assertIn("add_nucleotide(imol, chain_id, res_no)", sheet)
        self.assertNotIn("get_monomer", sheet)     # absent from the fake


class BlockTest(unittest.TestCase):
    def test_extract_block(self):
        code, prose = agent.extract_block(
            "I will look.\n```coot\nprint(1)\n```\nthen")
        self.assertEqual((code, prose), ("print(1)", "I will look."))
        self.assertIsNone(agent.extract_block("no code")[0])
        self.assertEqual(agent.extract_block("```coot\nprint(2)")[0],
                         "print(2)")


class ExecutorTest(unittest.TestCase):
    def test_python_results_and_clean_traceback(self):
        result = executor.eval_python("x_test = 41\nprint(x_test + 1)")
        self.assertEqual((result["ok"], result["output"]), (True, "42\n"))
        result = executor.eval_python("imol = 1\ncoot.nope(1)")
        self.assertFalse(result["ok"])
        self.assertIn("AttributeError", result["error"])
        self.assertNotIn("SyntaxError", result["error"])

    def test_scheme_results(self):
        result = executor.eval_scheme('(display "hi") (molecule-name 1)')
        self.assertEqual((result["value"], result["repr"], result["output"]),
                         ("map.mtz", '"map.mtz"', "hi"))
        self.assertIn("unbound", executor.eval_scheme("(nope)")["error"])

    def test_snapshot(self):
        import base64
        image = executor.snapshot()
        self.assertEqual(image["media_type"], "image/png")
        self.assertTrue(base64.b64decode(image["data"])
                        .startswith(b"\x89PNG"))


if __name__ == "__main__":
    unittest.main()
