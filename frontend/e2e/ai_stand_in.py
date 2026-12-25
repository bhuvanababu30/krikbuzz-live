"""Answers like the AI service would, so no key or money is needed."""
import json
import sys
import time
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer


def reply_to(content):
    if not content.startswith("{"):  # Ask the Match
        facts = content.split("Facts:\n")[1].split("\n\nQuestion:")[0]
        if "umpire" in content.split("Question:")[1]:
            return json.dumps({"can_answer": False, "facts": [], "answer": ""})
        time.sleep(1)
        return json.dumps({
            "can_answer": True, "facts": [1],
            "answer": facts.splitlines()[0].split(". ", 1)[1]})
    facts = json.loads(content)
    if "chat_message" in facts:
        allowed = "sneaky" not in facts["chat_message"]
        return json.dumps({"allowed": allowed, "category":
                           "none" if allowed else "harassment"})
    return f"The score is now {facts['score']}!"


class Handler(BaseHTTPRequestHandler):
    def do_POST(self):
        body = json.loads(self.rfile.read(int(self.headers["content-length"])))
        answer = json.dumps({
            "id": "msg_test", "type": "message", "role": "assistant",
            "model": body["model"], "stop_reason": "end_turn",
            "stop_sequence": None,
            "content": [{"type": "text",
                         "text": reply_to(body["messages"][0]["content"])}],
            "usage": {"input_tokens": 1, "output_tokens": 1}}).encode()
        self.send_response(200)
        self.send_header("content-type", "application/json")
        self.send_header("content-length", str(len(answer)))
        self.end_headers()
        self.wfile.write(answer)

    def log_message(self, *_):
        pass


ThreadingHTTPServer(("127.0.0.1", int(sys.argv[1])), Handler).serve_forever()
