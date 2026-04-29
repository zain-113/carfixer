import math
from django.shortcuts import render, redirect, get_object_or_404
from django.contrib.auth import logout, authenticate, login, update_session_auth_hash
from django.contrib.auth.models import User
from django.contrib import messages
from django.contrib.auth.decorators import login_required
from django.contrib.auth.forms import PasswordChangeForm
from .models import WorkshopProfile, ServiceRequest, Bid, ChatMessage, Notification
from django.db.models import Sum, Q, Count

# Haversine Formula (Global Utility)
def calculate_distance(lat1, lon1, lat2, lon2):
    if None in [lat1, lon1, lat2, lon2]: return float('inf')
    R = 6371.0
    dlat = math.radians(lat2 - lat1); dlon = math.radians(lon2 - lon1)
    a = math.sin(dlat / 2)**2 + math.cos(math.radians(lat1)) * math.cos(math.radians(lat2)) * math.sin(dlon / 2)**2
    c = 2 * math.asin(math.sqrt(a))
    return R * c

def landing_page(request): return render(request, 'frontend/landing.html')
def auth_page(request): return render(request, 'frontend/auth.html')

def customer_signup(request):
    if request.method == 'POST':
        full_name = request.POST.get('full_name'); email = request.POST.get('email')
        password = request.POST.get('password'); confirm_password = request.POST.get('confirm_password')
        if password != confirm_password: messages.error(request, "Passwords do not match!"); return redirect('login')
        if User.objects.filter(email=email).exists(): messages.error(request, "Email already exists!"); return redirect('login')
        try:
            user = User.objects.create_user(username=email, email=email, password=password); user.first_name = full_name; user.save()
            messages.success(request, f"Registration Successful! Please sign in."); return redirect('login')
        except Exception as e: messages.error(request, f"Error: {str(e)}"); return redirect('login')
    return redirect('login')

def customer_login(request):
    if request.method == 'POST':
        email = request.POST.get('login_email'); password = request.POST.get('login_password')
        user = authenticate(request, username=email, password=password)
        if user is not None:
            if hasattr(user, 'workshop_profile'): messages.error(request, "Please use Workshop Portal."); return redirect('login')
            login(request, user); return redirect('customer_dashboard')
        else: messages.error(request, "Invalid credentials!"); return redirect('login')
    return redirect('login')

@login_required(login_url='login')
def customer_dashboard(request):
    user_requests = ServiceRequest.objects.filter(customer=request.user).order_by('-created_at')
    for req in user_requests:
        req.unread_count = ChatMessage.objects.filter(service_request=req, receiver=request.user, is_read=False).count()
        workshop_users = ChatMessage.objects.filter(service_request=req).exclude(sender=request.user).values_list('sender', flat=True).distinct()
        req.chat_partners = User.objects.filter(id__in=workshop_users)
    return render(request, 'frontend/customer_dashboard.html', {'requests': user_requests})

@login_required(login_url='workshop_login')
def workshop_dashboard(request):
    if not hasattr(request.user, 'workshop_profile'): return redirect('workshop_login')
    profile = request.user.workshop_profile
    all_pending = ServiceRequest.objects.filter(status='Pending').order_by('-created_at')
    nearby_requests = []
    if profile.latitude and profile.longitude:
        for req in all_pending:
            if req.latitude and req.longitude:
                dist = calculate_distance(profile.latitude, profile.longitude, req.latitude, req.longitude)
                if dist <= 15.0:
                    req.distance_to_workshop = round(dist, 1); nearby_requests.append(req)
    
    # Dynamic Stats
    active_jobs_count = ServiceRequest.objects.filter(assigned_workshop=profile, status='Accepted').count()
    completed_jobs_count = ServiceRequest.objects.filter(assigned_workshop=profile, status='Completed').count()
    total_rev = ServiceRequest.objects.filter(assigned_workshop=profile, status='Completed').aggregate(Sum('final_price'))['final_price__sum'] or 0
    
    current_task = ServiceRequest.objects.filter(assigned_workshop=profile, status='Accepted').order_by('-created_at').first()
    
    return render(request, 'frontend/workshop_dashboard.html', {
        'profile': profile, 
        'requests': nearby_requests, 
        'active_jobs_count': active_jobs_count, 
        'completed_jobs_count': completed_jobs_count, 
        'total_revenue': total_rev,
        'current_task': current_task
    })

@login_required
def service_request_detail(request, request_id):
    service_request = get_object_or_404(ServiceRequest, id=request_id)
    # Check distancing logic again for display
    profile = request.user.workshop_profile if hasattr(request.user, 'workshop_profile') else None
    if profile and service_request.latitude and service_request.longitude and profile.latitude and profile.longitude:
        service_request.distance = round(calculate_distance(profile.latitude, profile.longitude, service_request.latitude, service_request.longitude), 1)
    
    return render(request, 'frontend/request_detail.html', {'service_request': service_request})

@login_required(login_url='workshop_login')
def accept_service_request(request, request_id):
    service_request = get_object_or_404(ServiceRequest, id=request_id)
    profile = request.user.workshop_profile
    
    if service_request.status == 'Pending':
        service_request.status = 'Accepted'
        service_request.assigned_workshop = profile
        service_request.save()
        
        # Trigger Notification for Customer
        Notification.objects.create(
            user=service_request.customer,
            message=f"Job Accepted: Your request for {service_request.vehicle_name} has been taken by {profile.shop_name}."
        )
        
        messages.success(request, f"You have successfully accepted the job for {service_request.vehicle_name}!")
        return redirect('workshop_dashboard')
    else:
        messages.error(request, "This job is no longer available.")
        return redirect('workshop_dashboard')

@login_required
def send_chat_message(request):
    if request.method == 'POST':
        request_id = request.POST.get('request_id'); receiver_id = request.POST.get('receiver_id'); text = request.POST.get('message_text')
        service_request = get_object_or_404(ServiceRequest, id=request_id); receiver = get_object_or_404(User, id=receiver_id)
        ChatMessage.objects.create(sender=request.user, receiver=receiver, service_request=service_request, message_text=text)
        
        # Trigger Notification for Receiver
        Notification.objects.create(
            user=receiver,
            message=f"New Chat Message regarding {service_request.vehicle_name}."
        )
        
        return redirect('chat_room', request_id=request_id, other_user_id=receiver_id)
    return redirect('customer_dashboard')

# Generic and inbox views
def workshop_messages_page(request): 
    chats = ChatMessage.objects.filter(Q(sender=request.user) | Q(receiver=request.user)).values('service_request', 'sender', 'receiver').distinct()
    sessions = []; processed = set()
    for c in chats:
        other_user_id = c['receiver'] if c['sender'] == request.user.id else c['sender']
        session_key = (c['service_request'], other_user_id)
        if session_key not in processed:
            req = ServiceRequest.objects.get(id=c['service_request']); other_user = User.objects.get(id=other_user_id)
            unread = ChatMessage.objects.filter(service_request=req, sender=other_user, receiver=request.user, is_read=False).count()
            last_msg = ChatMessage.objects.filter(service_request=req).filter(Q(sender=request.user, receiver=other_user) | Q(sender=other_user, receiver=request.user)).order_by('-timestamp').first()
            sessions.append({'request': req, 'customer': other_user, 'unread_count': unread, 'last_message': last_msg}); processed.add(session_key)
    return render(request, 'frontend/workshop_messages.html', {'sessions': sessions})

@login_required
def chat_view(request, request_id, other_user_id):
    service_request = get_object_or_404(ServiceRequest, id=request_id); other_user = get_object_or_404(User, id=other_user_id)
    if request.user != service_request.customer and not hasattr(request.user, 'workshop_profile'): return redirect('landing')
    ChatMessage.objects.filter(service_request=service_request, sender=other_user, receiver=request.user, is_read=False).update(is_read=True)
    messages_list = ChatMessage.objects.filter(service_request=service_request).filter(Q(sender=request.user, receiver=other_user) | Q(sender=other_user, receiver=request.user)).order_by('timestamp')
    return render(request, 'frontend/chat.html', {'service_request': service_request, 'other_user': other_user, 'chat_messages': messages_list})

def logout_user(request): logout(request); return redirect('landing')
@login_required(login_url='login')
def profile_page(request):
    if request.method == 'POST':
        user = request.user; user.first_name = request.POST.get('full_name'); user.email = request.POST.get('email'); user.save()
        messages.success(request, "Profile updated!"); return redirect('profile')
    return render(request, 'frontend/profile.html')

@login_required(login_url='login')
def change_password(request):
    if request.method == 'POST':
        form = PasswordChangeForm(request.user, request.POST)
        if form.is_valid():
            user = form.save(); update_session_auth_hash(request, user)
            messages.success(request, 'Password updated!'); return redirect('profile')
        else:
            for error in form.errors.values(): messages.error(request, error)
            return redirect('profile')
    return redirect('profile')

@login_required(login_url='workshop_login')
def workshop_profile_page(request): return render(request, 'frontend/workshop_profile.html', {'profile': request.user.workshop_profile})

@login_required(login_url='workshop_login')
def workshop_profile_update(request):
    if request.method == 'POST':
        profile = request.user.workshop_profile
        profile.shop_name = request.POST.get('shop_name'); profile.owner_name = request.POST.get('owner_name')
        profile.phone = request.POST.get('phone'); profile.cnic = request.POST.get('cnic'); profile.license_number = request.POST.get('license_num')
        profile.expertise = request.POST.get('expertise')
        lat = request.POST.get('latitude')
        lng = request.POST.get('longitude')
        profile.latitude = float(lat) if lat else None
        profile.longitude = float(lng) if lng else None
        if request.FILES.get('profile_pic'): profile.profile_pic = request.FILES.get('profile_pic')
        if request.FILES.get('shop_photo_1'): profile.shop_photo_1 = request.FILES.get('shop_photo_1')
        if request.FILES.get('shop_photo_2'): profile.shop_photo_2 = request.FILES.get('shop_photo_2')
        if request.FILES.get('shop_photo_3'): profile.shop_photo_3 = request.FILES.get('shop_photo_3')
        profile.save(); messages.success(request, "Workshop updated!"); return redirect('workshop_profile')
    return redirect('workshop_profile')

@login_required(login_url='login')
def post_service_request(request):
    if request.method == 'POST':
        vehicle = request.POST.get('vehicle_brand'); model = request.POST.get('vehicle_model')
        problem = request.POST.get('problem_description'); image = request.FILES.get('vehicle_image')
        lat = request.POST.get('latitude'); lng = request.POST.get('longitude')
        ServiceRequest.objects.create(customer=request.user, vehicle_name=f"{vehicle} {model}", problem_description=problem, image=image, latitude=lat, longitude=lng)
        messages.success(request, "Posted successfully!"); return redirect('customer_dashboard')
    return render(request, 'frontend/post_repair.html')

def workshop_signup(request):
    if request.method == 'POST':
        if User.objects.filter(email=request.POST.get('email')).exists(): messages.error(request, "Email exists!"); return redirect('workshop_login')
        try:
            user = User.objects.create_user(username=request.POST.get('email'), email=request.POST.get('email'), password=request.POST.get('password'))
            WorkshopProfile.objects.create(user=user, shop_name=request.POST.get('shop_name'), owner_name=request.POST.get('owner_name'), cnic=request.POST.get('cnic'), license_number=request.POST.get('license_num'), phone=request.POST.get('phone'))
            messages.success(request, "Registration successful!"); return redirect('workshop_login')
        except Exception as e: messages.error(request, f"Error: {e}"); return redirect('workshop_login')
    return redirect('workshop_login')

def workshop_login(request) :
    if request.method == 'POST':
        user = authenticate(request, username=request.POST.get('login_email'), password=request.POST.get('login_password'))
        if user is not None and hasattr(user, 'workshop_profile'): login(request, user); return redirect('workshop_dashboard')
        messages.error(request, "Invalid credentials!"); return redirect('workshop_login')
    return redirect('workshop_login')

def workshop_auth_page(request): return render(request, 'frontend/workshop_auth.html')
def services_page(request): return render(request, 'frontend/services.html')
def help_page(request): return render(request, 'frontend/help.html')
@login_required(login_url='workshop_login')
def workshop_jobs_page(request): 
    if not hasattr(request.user, 'workshop_profile'): return redirect('workshop_login')
    jobs = ServiceRequest.objects.filter(assigned_workshop=request.user.workshop_profile, status='Accepted').order_by('-created_at')
    return render(request, 'frontend/workshop_jobs.html', {'jobs': jobs, 'profile': request.user.workshop_profile})

@login_required(login_url='workshop_login')
def complete_job(request, request_id):
    if request.method == 'POST':
        service_request = get_object_or_404(ServiceRequest, id=request_id, assigned_workshop=request.user.workshop_profile)
        final_price = request.POST.get('final_price')
        service_request.status = 'Completed'
        service_request.final_price = final_price if final_price else 0
        service_request.save()
        
        Notification.objects.create(
            user=service_request.customer,
            message=f"Job Completed: {service_request.vehicle_name} has been marked as completed. Total: PKR {final_price}."
        )
        messages.success(request, f"Job for {service_request.vehicle_name} marked as completed!")
    return redirect('workshop_dashboard')

@login_required(login_url='workshop_login')
def earnings_page(request):
    if not hasattr(request.user, 'workshop_profile'): return redirect('workshop_login')
    completed_jobs = ServiceRequest.objects.filter(assigned_workshop=request.user.workshop_profile, status='Completed').order_by('-created_at')
    total_revenue = completed_jobs.aggregate(Sum('final_price'))['final_price__sum'] or 0
    return render(request, 'frontend/earnings.html', {
        'jobs': completed_jobs, 
        'total_revenue': total_revenue,
        'profile': request.user.workshop_profile
    })

def privacy_policy(request): return render(request, 'frontend/privacy.html')
def terms_of_service(request): return render(request, 'frontend/terms.html')
