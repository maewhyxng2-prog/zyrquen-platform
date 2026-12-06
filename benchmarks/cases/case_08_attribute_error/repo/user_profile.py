def get_username(user):
    if user is None: return "GUEST"
    return user.name.upper()
def is_logged_in(user):
    return user is not None
