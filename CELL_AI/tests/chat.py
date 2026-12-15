"""Run against the fixed TinyStories inputs on the Linux builder."""
from pathlib import Path
import subprocess
import unittest

root = Path(__file__).resolve().parents[1]
program = [str(root/'build/chat-reference'), 'build/stories15M.bin',
           'build/llama2.c/tokenizer.bin']


def run(text, seed='42'):
    return subprocess.run(program+[seed], cwd=root, input=text, capture_output=True,
                          text=True, timeout=120)


class Dialogue(unittest.TestCase):
    def test_chat(self):
        p = run('What is your favorite color?\nWhy do you like it?\n'
                'Can we fly to the moon?\n/reset\nHello! My name is Tom.\n/exit\n')
        self.assertEqual(p.returncode, 0, p.stderr)
        replies = [line.split('Lily › ')[1] for line in p.stdout.splitlines() if 'Lily › ' in line]
        self.assertEqual(len(replies), 4)
        self.assertIn('pink', replies[0])
        self.assertIn('Новый диалог.', p.stdout)
        self.assertTrue(all(replies))
        self.assertEqual(p.stderr, '')

    def test_limits_and_commands(self):
        p = run('  \n/help\n' + 'x'*600 + '\n' + 'a '*230 + '\n/reset\n/quit\nignored\n')
        self.assertEqual(p.returncode, 0, p.stderr)
        self.assertIn('Слишком длинная строка', p.stdout)
        self.assertIn('слишком длинная для контекста', p.stdout)
        self.assertNotIn('Lily › ', p.stdout)
        self.assertNotEqual(run('', '0').returncode, 0)
        self.assertNotEqual(run('', '123abc').returncode, 0)

    def test_history_rollover(self):
        p = run('Do you want to play outside?\n'*13)
        self.assertEqual(p.returncode, 0, p.stderr)
        self.assertEqual(p.stdout.count('Lily › '), 13)
        self.assertIn('Контекст заполнен.', p.stdout)
        self.assertNotIn('ERROR', p.stderr)


if __name__ == '__main__':
    unittest.main()
