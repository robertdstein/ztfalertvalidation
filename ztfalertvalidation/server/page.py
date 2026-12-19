"""
The html of the index page
"""

from jinja2 import Template

INDEX = Template("""<!doctype html>
<html lang="en">
<head>
<meta charset="utf-8">
<title>ZTF alert validation</title>
{% if running %}<meta http-equiv="refresh" content="15">{% endif %}
<style>
body {
  font: 16px/1.5 system-ui, -apple-system, "Segoe UI", sans-serif;
  color: #16181d;
  margin: 4rem auto;
  max-width: 30rem;
  padding: 0 1.5rem;
}
h1 { font-size: 1.3rem; margin-bottom: 1.5rem; }
ul { list-style: none; padding: 0; }
li { border-top: 1px solid #e2e5ea; padding: 0.6rem 0; }
a { color: #2f6f9f; text-decoration: none; }
a:hover { text-decoration: underline; }
p { color: #6b7280; }
form { border-top: 1px solid #e2e5ea; padding-top: 1rem; }
label { display: block; margin-bottom: 0.4rem; }
input, button { font: inherit; padding: 0.3rem 0.5rem; }
h2 { font-size: 1rem; margin-top: 2.5rem; }
pre {
  background: #f6f7f9;
  font-size: 0.75rem;
  line-height: 1.4;
  max-height: 25rem;
  overflow: auto;
  padding: 0.8rem;
  white-space: pre-wrap;
}
</style>
</head>
<body>
<h1>ZTF alert validation</h1>
{% if nights %}
<ul>
{% for night in nights %}
<li><a href="/{{ night }}">{{ night }}</a></li>
{% endfor %}
</ul>
{% else %}
<p>No night has been validated yet.</p>
{% endif %}
<p class="due">The night of {{ due_night }} is due at {{ due }}.</p>
<form method="post">
<label for="night">Validate another night</label>
<input id="night" name="night" placeholder="YYYYMMDD" pattern="[0-9]{8}" required>
<button type="submit">Request</button>
</form>
{% if requested %}
<p class="due">Waiting to be validated: {{ requested|join(", ") }}.</p>
{% endif %}
{% if log %}
<h2>Log</h2>
<pre>{{ log|e }}</pre>
{% endif %}
</body>
</html>
""")
