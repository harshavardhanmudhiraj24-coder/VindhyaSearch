import re


class QueryProcessor:

    MAX_QUERY_LENGTH = 200
    MAX_QUERY_TERMS = 20

    @staticmethod
    def tokenize(query):
        if not isinstance(query, str):
            return []

        return re.findall(
            r"[a-z0-9]+",
            query.lower()
        )

    @classmethod
    def process(cls, query):

        if not isinstance(query, str):
            return ""

        if len(query) > cls.MAX_QUERY_LENGTH:
            query = query[:cls.MAX_QUERY_LENGTH]

        tokens = cls.tokenize(query)

        tokens = tokens[:cls.MAX_QUERY_TERMS]

        return " ".join(tokens)
