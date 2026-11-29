from radio_store import open_store, transaction


def open_director_store(path, *, readonly=False):
    return open_store(path, readonly=readonly)


def director_write(path):
    return transaction(open_director_store, path, write=True)


def director_read(path):
    return transaction(open_director_store, path, write=False)
