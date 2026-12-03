def make_step(event, effect, retired):
    return dict(**event.document(), effect=effect, retired=retired)


def retirement(members, subscriptions, routers, cause, **position):
    return [dict(table=table, cause=cause, **position, **entry)
            for table, entries in (('member', members), ('subscription', subscriptions),
                                   ('router', routers))
            for entry in entries]
