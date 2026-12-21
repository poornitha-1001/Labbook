import os, tempfile, unittest
os.environ["DB_PATH"] = os.path.join(tempfile.mkdtemp(), "t.db"); os.environ["ADMIN_PASSWORD"] = "admin123"
from app import app
app.testing = True

def client(usn=None, pw="secret1"):
    c = app.test_client()
    if usn:
        if usn != "ADMIN": c.post("/register", data=dict(name="S", usn=usn, password=pw))
        c.post("/login", data=dict(usn=usn, password=pw))
    return c

def book(c, day="2099-01-05", eid=4):
    return c.post(f"/book/{eid}", data=dict(day=day, slot="09:00-10:00", purpose="lab"), follow_redirects=True).get_data(True)

class T(unittest.TestCase):
    def test1_register_login(self): self.assertIn("Logout", client("U1").get("/").get_data(True))
    def test2_wrong_password(self):
        r = client().post("/login", data=dict(usn="U1", password="bad")); self.assertIn("Wrong USN", r.get_data(True))
    def test3_book(self): self.assertIn("Booking request sent", book(client("U2")))
    def test4_full_slot(self): self.assertIn("No units left", book(client("U3")))
    def test5_past_date(self): self.assertIn("Choose today", book(client("U3"), "2000-01-01"))
    def test6_admin_only(self): self.assertEqual(client("U3").get("/admin").status_code, 403)
    def test7_approve(self):
        a = client("ADMIN", "admin123"); a.post("/admin/1/Approved"); self.assertIn("Approved", a.get("/admin").get_data(True))
    def test8_cancel(self):
        c = client("U2"); c.post("/cancel/1"); self.assertIn("Cancelled", c.get("/mine").get_data(True))
    def test9_search(self): self.assertIn("Arduino", client().get("/?q=IoT").get_data(True))

if __name__ == "__main__": unittest.main()
