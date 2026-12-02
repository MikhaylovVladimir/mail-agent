import json
import tempfile
import unittest
from pathlib import Path
from types import SimpleNamespace
import quality_gmail_session as m
from mail_provider import Mail, Attachment

class TestPrivateSession(unittest.TestCase):
 def test_cases_never_generate_specific_subject_for_security_email(self):
  scan=SimpleNamespace(messages=[Mail('1','A <a@example.org>','Код подтверждения','secret','2026-01-01'),
      Mail('2','A <a@example.org>','Рабочий документ','body','2026-01-02',attachments=[Attachment('a','plan.txt',12)])],complete=True)
  cases=m.scenarios(scan); prompts=' '.join(s for _,_,turns,_ in cases for s in turns)
  self.assertNotIn('Код подтверждения',prompts)
  self.assertIn('Рабочий документ',prompts)
  self.assertIn('plan.txt',prompts)
 def test_does_not_treat_logo_as_document(self):
  scan=SimpleNamespace(messages=[Mail('1','A <a@example.org>','Рассылка','text','2026-01-01',attachments=[Attachment('a','logo.png',12)])],complete=True)
  self.assertNotIn('C12',[c[0] for c in m.scenarios(scan)])
 def test_html_escapes_private_untrusted_message(self):
  meta={'model':'9b','thinking':'no','messages':1,'complete':True}
  rows=[{'case':'C1','category':'search','turn':1,'question':'<script>','answer':'<img onerror=alert(1)>',
    'expected':'x','status':'review','seconds':1,'action':'answer'}]
  with tempfile.TemporaryDirectory() as d:
   m.persist(Path(d),meta,rows)
   page=(Path(d)/'LOCAL_PRIVATE_журнал.html').read_text(encoding='utf-8')
   self.assertNotIn('<script>',page);self.assertNotIn('<img onerror=',page)
   self.assertEqual(json.loads((Path(d)/'LOCAL_PRIVATE_журнал.json').read_text(encoding='utf-8'))['turns'][0]['answer'],rows[0]['answer'])

if __name__=='__main__':unittest.main()
