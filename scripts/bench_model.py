"""Model probes only. Remove training-mask markers unsupported by llama-cpp-python 0.3.16."""

import re
from unittest.mock import patch
from llama_cpp import Llama, llama_chat_format


def load_model(**kwargs):
    formatter = llama_chat_format.Jinja2ChatFormatter

    def compatible(template, **kw):
        template = re.sub(r"{%-?\s*(?:end)?generation\s*-?%}", "", template)
        return formatter(template=template, **kw)

    with patch.object(llama_chat_format, "Jinja2ChatFormatter", compatible):
        return Llama(**kwargs)
