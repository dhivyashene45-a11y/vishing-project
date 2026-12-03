"""A tiny in-memory stand-in for Firestore."""


class Doc:
    def __init__(self, store, name, key):
        self.store, self.name, self.id = store, name, key

    def get(self, transaction=None):
        return Snap(self.id, self.store.setdefault(self.name, {}).get(self.id))

    def set(self, data):
        self.store.setdefault(self.name, {})[self.id] = dict(data)

    def update(self, data):
        self.store[self.name][self.id].update(data)

    def delete(self):
        self.store[self.name].pop(self.id, None)


class Snap:
    def __init__(self, key, data):
        self.id, self.data, self.exists = key, data, data is not None

    def to_dict(self):
        return dict(self.data) if self.exists else None


class Query:
    def __init__(self, store, name, tests=()):
        self.store, self.name, self.tests = store, name, tests

    def document(self, key):
        return Doc(self.store, self.name, key)

    def where(self, field, op, value):
        assert op == "=="
        return Query(self.store, self.name, (*self.tests, (field, value)))

    def stream(self):
        for key, data in list(self.store.get(self.name, {}).items()):
            if all(data.get(f) == v for f, v in self.tests):
                yield Snap(key, data)


class Tx:
    def set(self, ref, data):
        ref.set(data)

    def update(self, ref, data):
        ref.update(data)


class FakeDb:
    def __init__(self, **collections):
        self.store = collections

    def collection(self, name):
        return Query(self.store, name)
