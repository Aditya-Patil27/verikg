"""Question answering over the verified graph, behind a verified semantic cache.

A question is answered only from triples that passed the judges, each with the
sentence it came from. When the graph holds nothing that answers it, the reply
says so; no model writes free text into an answer.
"""
