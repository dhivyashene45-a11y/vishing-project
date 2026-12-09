"""A tiny in-memory stand-in for Firestore."""


class Doc:
    def __init__(self, store, name, key):
        self.store, self.name, self.id = store, name, key

    def get(self, transaction=None):
        return Snap(self.id, self.store.setdefault(self.name, {}).get(self.id), self)

    def collection(self, name):
        return Query(self.store, f"{self.name}/{self.id}/{name}")

    def set(self, data):
        self.store.setdefault(self.name, {})[self.id] = dict(data)

    def update(self, data):
        self.store[self.name][self.id].update(data)

    def delete(self):
        self.store[self.name].pop(self.id, None)


class Snap:
    def __init__(self, key, data, reference=None):
        self.id, self.data, self.exists, self.reference = key, data, data is not None, reference

    def to_dict(self):
        return dict(self.data) if self.exists else None


class Query:
    def __init__(self, store, name, tests=()):
        self.store, self.name, self.tests = store, name, tests

    def document(self, key):
        return Doc(self.store, self.name, key)

    def where(self, field=None, op=None, value=None, *, filter=None):
        assert filter is not None and field is None, "use where(filter=FieldFilter(...)) like the backend"
        field, op, value = filter.field_path, filter.op_string, filter.value
        assert op == "=="
        return Query(self.store, self.name, (*self.tests, (field, value)))

    def stream(self, transaction=None):
        for key, data in list(self.store.get(self.name, {}).items()):
            if all(data.get(f) == v for f, v in self.tests):
                yield Snap(key, data, Doc(self.store, self.name, key))


class Tx:
    def set(self, ref, data):
        ref.set(data)

    def delete(self, ref):
        ref.delete()

    def update(self, ref, data):
        ref.update(data)


class FakeDb:
    def __init__(self, **collections):
        self.store = collections

    def collection(self, name):
        return Query(self.store, name)

    def get_all(self, refs):
        for ref in refs:
            yield ref.get()

    def transaction(self):
        return Tx()
