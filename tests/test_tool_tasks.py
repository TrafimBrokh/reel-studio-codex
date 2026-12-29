"""Offline checks for persistent, single-owner editor tasks and notification replies."""
import json
from pathlib import Path
import shutil
import subprocess
import sys
import tempfile
import time
import unittest
from unittest.mock import patch

SCRIPTS = Path(__file__).resolve().parents[1] / "plugins/reel-studio/skills/edit/scripts"
sys.path.insert(0, str(SCRIPTS))
import studio
import tool_tasks as tasks


class QueueTests(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory(prefix="task tests ")
        self.addCleanup(tmp.cleanup)
        self.root = Path(tmp.name).resolve()
        library = patch.object(tasks, "LIBRARY", self.root/"private")
        library.start()
        self.addCleanup(library.stop)
        self.project = dict(version=2, fps=25, clips=[
            dict(kind="text", id="a", caption=True, text="Проверка", at=.04, duration=.4, track=1)])
        self.file = self.root/"Черновик 1.json"
        self.file.write_text(json.dumps(self.project))
        self.session = studio.Project(self.file, self.root)

    def send(self, action, **data):
        with self.session.lock:
            return tasks.handle(self.session, dict(data, action=action, project=self.project))

    def wait(self, state, index=0):
        deadline = time.monotonic()+15
        while time.monotonic() < deadline:
            row = tasks.status(self.session)["tasks"][index]
            if row["state"] == state:
                return row
            time.sleep(.025)
        self.fail(str(row))

    def test_persistence_reply_and_catchup(self):
        with tasks.scheduler(self.session):
            task = self.send("create", kind="analysis", title="Тест", interval=3600, confirm=True)["tasks"][0]
            args = dict(id=task["id"])
            row = self.wait("waiting")
            with self.assertRaises(ValueError):
                self.send("reply", **args, notice="stale", answer="run")
            self.send("reply", **args, notice=row["notice"], answer="later")
            later = self.wait("scheduled")
            self.assertGreater(later["due"], int(time.time())+500)
            with self.assertRaises(ValueError):
                tasks.Queue(self.session)
        with tasks.scheduler(self.session):
            self.assertEqual(self.wait("scheduled"), later)
            self.send("start", **args)
            self.send("reply", **args, notice=self.wait("waiting")["notice"], answer="skip")
            row = self.wait("scheduled")
            self.assertGreater(row["due"], int(time.time())+3500)
            self.send("edit", **args, kind="captions", title="Будильник", interval=3600, confirm=True)
            note = self.wait("waiting")["notice"]
            # The worker should read a later saved version only at launch.
            self.session.save(dict(self.project, clips=[dict(self.project["clips"][0], text="Обновлено")]))
            self.send("reply", **args, notice=note, answer="run")
            row = self.wait("scheduled")
            self.assertEqual(row["runs"], 1)
            url = self.send("download", **args)["url"]
            self.assertIn("Обновлено", self.session.files[url].read_text())
            self.send("read", **args, notice=row["notice"])
            self.assertIsNone(self.wait("scheduled")["notice"])
            self.send("cancel", **args)
            self.assertEqual(self.send("remove", **args)["tasks"], [])
        row = dict(due=1000, interval=3600)
        tasks.next_run(row, 1000+3600*10+15)
        self.assertEqual(row["due"], 1000+3600*11)

    def test_failure_retry_and_download_guard(self):
        with tasks.scheduler(self.session):
            self.file.write_text("{}")
            self.send("create", kind="analysis", title="Ошибка")
            task = self.wait("failed")
            self.assertIn("диске", task["message"])
            self.file.write_bytes(self.session.raw)
            self.send("start", id=task["id"])
            row = self.wait("done")
            self.assertEqual(row["runs"], 2)
            result = self.session.files[self.send("download", id=row["id"])["url"]]
            self.assertEqual(json.loads(result.read_text())["frames"], 11)
            result.unlink()
            result.symlink_to(self.file)
            with self.assertRaises(ValueError):
                self.send("download", id=row["id"])

    def test_cancel_running_then_dispatch_next(self):
        sleeper = self.root/"slow fixture.py"
        sleeper.write_text("import time\nfrom pathlib import Path\n"
                           "Path(__file__).with_suffix('.ready').touch()\ntime.sleep(30)\n")
        with tasks.scheduler(self.session):
            with patch.object(tasks, "RUNNER", sleeper):
                self.send("create", kind="render", title="Долгая")
                task = self.wait("running")
                deadline = time.monotonic()+10
                while not sleeper.with_suffix(".ready").is_file() and time.monotonic() < deadline:
                    time.sleep(.025)
                self.assertTrue(sleeper.with_suffix(".ready").is_file())
            self.send("create", kind="analysis", title="Следующая")
            self.wait("queued", 1)
            self.send("cancel", id=task["id"])
            self.wait("done", 1)
            self.wait("cancelled")
            self.assertEqual(len(list((self.root/"exports").iterdir())), 1)

    def test_validation_and_recovery(self):
        with tasks.scheduler(self.session):
            for bad in (dict(kind="shell"),dict(title=""),dict(due=-1),dict(interval=True),dict(confirm="yes")):
                with self.assertRaises(ValueError):
                    self.send("create", **dict(dict(kind="analysis", title="Тест"), **bad))
            self.send("create", kind="captions", title="Тест", due=int(time.time())+120)
            path = self.session.task_queue.path
        rows = json.loads(path.read_text())
        rows[0]["state"] = "running"
        path.write_text(json.dumps(rows))
        with tasks.scheduler(self.session):
            self.assertIn("закрылся", self.wait("failed")["message"])

    @unittest.skipUnless(shutil.which("node"), "Node unavailable")
    def test_notification_label_and_registration(self):
        script = SCRIPTS.parent/"assets/editor/tools/tasks.js"
        fixture = """
        const assert = require("node:assert/strict");
        let banner, tool;
        global.document = {createElement:()=>({style:{},setAttribute(){}}),body:{append:x=>banner=x}};
        global.registerTool = x=>tool=x;
        global.setTimeout = ()=>0;
        global.request = async path=>{
          assert.equal(path,"tasks");
          return {tasks:[{id:"id",title:"A",state:"waiting",notice:"reply"}]};
        };
        require(process.argv[1]);
        setImmediate(()=>{
          assert.equal(tool.id,"tasks");
          assert.equal(banner.hidden,false);
          assert.equal(banner.textContent,"Ответить · A");
          assert.equal(typeof banner.onclick,"function");
        });
        """
        subprocess.run(["node", "-e", fixture, str(script)], check=True)


if __name__ == "__main__":
    unittest.main()
