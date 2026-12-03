import unittest

import harness
from bandicoot_ai import scheme


class SchemeTest(unittest.TestCase):
    def setUp(self):
        import __main__
        self.interp = scheme.Interpreter([__main__.__dict__, harness.coot])
        self.ev = self.interp.eval_string

    def test_arithmetic_and_literals(self):
        self.assertEqual(self.ev("(+ 1 2 3)"), 6)
        self.assertEqual(self.ev("(/ 7 2)"), 3.5)
        self.assertEqual(self.ev("(/ 6 2)"), 3)
        self.assertEqual(self.ev('(string-append "a" (number->string 2))'),
                         "a2")
        self.assertEqual(self.ev("'(1 \"a\" b)"), [1, "a", "b"])

    def test_coot_names_map_to_python(self):
        self.assertEqual(self.ev("(molecule-name 0)"), "model.pdb")
        self.assertIs(self.ev("(valid-model-molecule? 0)"), True)
        self.assertEqual(self.ev("(active-residue)"),
                         [0, "A", 12, "", " CA ", ""])
        self.assertEqual(scheme.python_name_candidates("valid-model-molecule?")[0],
                         "valid_model_molecule_qm")

    def test_definitions_and_closures(self):
        self.assertEqual(self.ev("(define (sq x) (* x x)) (map sq '(1 2 3))"),
                         [1, 4, 9])
        self.assertEqual(self.ev("(define n 5) (set! n (+ n 1)) n"), 6)
        self.assertEqual(self.ev("((lambda (a . rest) rest) 1 2 3)"), [2, 3])
        self.assertEqual(self.ev("((lambda args args) 1 2)"), [1, 2])
        self.assertEqual(self.ev("(define (f a . more) (list a more)) "
                                 "(f 1 2 3)"), [1, [2, 3]])
        self.assertEqual(self.ev("(define (g . all) all) (g 1 2)"), [1, 2])
        self.assertEqual(self.ev("(f 1)"), [1, []])

    def test_control_forms(self):
        self.assertEqual(self.ev(
            "(let loop ((i 0) (acc '())) (if (< i 3) "
            "(loop (+ i 1) (cons i acc)) (reverse acc)))"), [0, 1, 2])
        self.assertEqual(self.ev("(do ((i 0 (+ i 1)) (s 0 (+ s i))) "
                                 "((>= i 4) s))"), 6)
        self.assertEqual(self.ev(
            "(let* ((a 2) (b (* a 3))) (cond ((> b 10) 'big) "
            "((= b 6) 'six) (else 'small)))"), "six")
        self.assertEqual(self.ev("(define k 0) (while (< k 3) "
                                 "(set! k (+ k 1))) k"), 3)
        self.assertEqual(self.ev("(case 2 ((1) 'one) ((2 3) 'few) "
                                 "(else 'many))"), "few")

    def test_truth(self):
        self.assertEqual(self.ev("(if '() 1 2)"), 1)
        self.assertEqual(self.ev("(if #f 1 2)"), 2)
        self.assertEqual(self.ev("(and 1 2)"), 2)
        self.assertIs(self.ev("(or #f #f)"), False)

    def test_higher_order_with_coot(self):
        self.assertEqual(self.ev(
            "(filter (lambda (i) (valid-model-molecule? i)) "
            "(iota (graphics-n-molecules)))"), [0])
        del harness.coot.log[:]
        self.ev("(for-each (lambda (c) (set-rotation-centre 1 2 3)) "
                "(chain-ids 0))")
        self.assertEqual(len(harness.coot.log), 2)

    def test_pairs_format_and_printer(self):
        self.assertEqual(self.ev("(car '(1 . 2))"), 1)
        self.assertEqual(self.ev("(cdr '(1 . 2))"), 2)
        self.assertEqual(self.ev('(format #f "~a-~s" "x" "y")'), 'x-"y"')
        self.assertEqual(scheme.to_scheme([1, "a", True, [2.5]]),
                         '(1 "a" #t (2.5))')

    def test_errors(self):
        with self.assertRaisesRegex(scheme.SchemeError, "no_such_thing"):
            self.ev("(no-such-thing 1)")
        with self.assertRaises(scheme.SchemeError):
            self.ev("(+ 1")
        with self.assertRaises(scheme.SchemeError):
            self.ev('"unterminated')


if __name__ == "__main__":
    unittest.main()
