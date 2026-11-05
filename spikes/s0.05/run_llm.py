import json, os, sys, time, urllib.request
n = sys.argv[1]
d = json.load(open(f"lecture-{n}.json"))
w = d["results"]["transcripts"][0]["transcript"].split()
chunks = [" ".join(w[i:i+150]) for i in range(0, len(w), 150)]
prompt = ("Bạn nhận bản ghi lời tự động (có thể sai chính tả) của một buổi học, chia thành các đoạn đánh số. "
  'Trả về DUY NHẤT JSON: {"summary": "<5-8 câu tiếng Việt>", "chapters": [{"title": "<tiêu đề ngắn>", "start_chunk": <số>}]} '
  "với 4-10 chương, start_chunk tăng dần, chương đầu bắt đầu từ 0.\n\n" + "\n".join(f"[{i}] {c}" for i, c in enumerate(chunks)))
body = {"model": "gpt-6-luna", "messages": [{"role": "user", "content": prompt}], "response_format": {"type": "json_object"}, "temperature": 0.2}
req = urllib.request.Request("https://chat.trollllm.xyz/v1/chat/completions", json.dumps(body).encode(),
  {"Authorization": "Bearer " + os.environ["TROLLLLM_API_KEY"], "Content-Type": "application/json", "User-Agent": "syncstream-spike"})
t = time.time()
r = json.load(urllib.request.urlopen(req, timeout=300))
out = r["choices"][0]["message"]["content"]
j = json.loads(out)
ok = all(isinstance(c.get("start_chunk"), int) and 0 <= c["start_chunk"] < len(chunks) for c in j["chapters"])
print(f"== {n}: {len(chunks)} đoạn, {time.time()-t:.1f}s, usage={r['usage']}, chapters_ok={ok}")
json.dump(j, open(f"summary-{n}.json", "w"), ensure_ascii=False, indent=1)
print(json.dumps(j, ensure_ascii=False, indent=1)[:2500])
