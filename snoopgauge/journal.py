def make_step(event, effect, retired, basis=None):
    return dict(**event.document(), effect=effect, retired=retired, basis=basis)


def retirement(members, routers, cause, **position):
    return [dict(table=table, cause=cause, **position, **entry)
            for table, entries in (('member', members), ('router', routers))
            for entry in entries]
