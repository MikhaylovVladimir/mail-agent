import json,tempfile,unittest
from pathlib import Path
from session_journal import SessionJournal

class SessionJournalTests(unittest.TestCase):
 def test_turns_persist_and_html_escapes(self):
  with tempfile.TemporaryDirectory() as d:
   log=SessionJournal(d)
   log.append('Вы','Найди <script>alert(1)</script>','9b','http://127.0.0.1:22227/v1')
   log.append('Помощник','Письмо не найдено','9b','http://127.0.0.1:22227/v1')
   events=[json.loads(line) for line in log.events.read_text(encoding='utf-8').splitlines()]
   self.assertEqual(len(events),2);self.assertEqual(events[0]['text'],'Найди <script>alert(1)</script>')
   page=log.view.read_text(encoding='utf-8');self.assertNotIn('<script>',page)
   self.assertIn('Письмо не найдено',page);self.assertIn('&lt;script&gt;',page)
 def test_sessions_do_not_overwrite(self):
  with tempfile.TemporaryDirectory() as d:
   a=SessionJournal(d);b=SessionJournal(d);self.assertNotEqual(a.folder,b.folder)

if __name__=='__main__':unittest.main()
