def profile_check(request):
    has_profile = False
    if request.user.is_authenticated:
        try:
            has_profile = hasattr(request.user, 'workshop_profile')
        except Exception:
            has_profile = False
    return {'has_workshop_profile': has_profile}
