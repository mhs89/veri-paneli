import base64, json, subprocess, time, urllib.request
p = subprocess.Popen(["chromedriver", "--port=9515"], stdout=subprocess.DEVNULL); time.sleep(3)
def c(y, d=None, m=None):
    r = urllib.request.Request("http://localhost:9515" + y, json.dumps(d).encode() if d is not None else None, {"Content-Type": "application/json"}, method=m)
    return json.load(urllib.request.urlopen(r, timeout=90))["value"]
s = "/session/" + c("/session", {"capabilities": {"alwaysMatch": {"goog:chromeOptions": {"args": ["--headless=new", "--no-sandbox", "--window-size=760,760", "--hide-scrollbars"]}}}})["sessionId"]
c(s + "/url", {"url": "http://localhost:8599"}); time.sleep(35)
print(c(s + "/execute/sync", {"script": "const e=[...document.querySelectorAll('summary')].find(x=>x.innerText.includes('zlemedeki kurallar')); if(e) e.scrollIntoView(); return !!e", "args": []})); time.sleep(3)
print("\nBASLA"); b = c(s + "/screenshot"); print("\n".join(b[i:i+400] for i in range(0, len(b), 400))); print("BITTI")
c(s, m="DELETE"); p.kill()
