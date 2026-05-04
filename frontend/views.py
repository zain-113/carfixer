import math
from django.shortcuts import render, redirect, get_object_or_404
from django.contrib.auth import logout, authenticate, login, update_session_auth_hash
from django.contrib.auth.models import User
from django.contrib import messages
from django.contrib.auth.decorators import login_required
from django.contrib.auth.forms import PasswordChangeForm
from .models import WorkshopProfile, UserProfile, ServiceRequest, Bid, ChatMessage, Notification
from django.db.models import Sum, Q, Count, Avg
from django.contrib.admin.views.decorators import staff_member_required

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
    if not hasattr(request.user, 'workshop_profile'):
        messages.error(request, "Access denied. Workshop profile missing.")
        return redirect('workshop_login')
        
    profile = request.user.workshop_profile
    all_pending = ServiceRequest.objects.filter(status='Pending').order_by('-created_at')
    nearby_requests = []
    
    for req in all_pending:
        # If both have location, calculate distance
        if profile.latitude and profile.longitude and req.latitude and req.longitude:
            try:
                dist = calculate_distance(float(profile.latitude), float(profile.longitude), float(req.latitude), float(req.longitude))
                req.distance_to_workshop = round(dist, 1)
                if dist <= 15.0:
                    nearby_requests.append(req)
            except Exception:
                # Fallback: if distance calc fails, show it anyway
                nearby_requests.append(req)
        else:
            # If any location is missing, show the request to all workshops
            nearby_requests.append(req)
    
    # Dynamic Stats
    active_jobs = ServiceRequest.objects.filter(assigned_workshop=profile, status='Accepted').order_by('-created_at')
    completed_jobs = ServiceRequest.objects.filter(assigned_workshop=profile, status='Completed').order_by('-created_at')
    
    active_jobs_count = active_jobs.count()
    completed_jobs_count = completed_jobs.count()
    total_rev = completed_jobs.aggregate(Sum('final_price'))['final_price__sum'] or 0
    
    current_task = active_jobs.first()
    
    return render(request, 'frontend/workshop_dashboard.html', {
        'profile': profile, 
        'requests': nearby_requests, 
        'active_jobs': active_jobs,
        'completed_jobs': completed_jobs,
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
@login_required(login_url='login')
def workshop_messages_page(request): 
    # Use login_url='workshop_login' if the user is a workshop
    if hasattr(request.user, 'workshop_profile'):
        login_redirect = 'workshop_login'
    else:
        login_redirect = 'login'
        
    chats = ChatMessage.objects.filter(Q(sender=request.user) | Q(receiver=request.user)).values('service_request', 'sender', 'receiver').distinct()
    sessions = []; processed = set()
    for c in chats:
        other_user_id = c['receiver'] if c['sender'] == request.user.id else c['sender']
        if not other_user_id: continue
        session_key = (c['service_request'], other_user_id)
        if session_key not in processed:
            try:
                req = ServiceRequest.objects.get(id=c['service_request'])
                other_user = User.objects.get(id=other_user_id)
                unread = ChatMessage.objects.filter(service_request=req, sender=other_user, receiver=request.user, is_read=False).count()
                last_msg = ChatMessage.objects.filter(service_request=req).filter(Q(sender=request.user, receiver=other_user) | Q(sender=other_user, receiver=request.user)).order_by('-timestamp').first()
                sessions.append({'request': req, 'customer': other_user, 'unread_count': unread, 'last_message': last_msg})
                processed.add(session_key)
            except (ServiceRequest.DoesNotExist, User.DoesNotExist):
                continue
    
    # If workshop, render workshop template, else customer could also have an inbox if we want
    if hasattr(request.user, 'workshop_profile'):
        return render(request, 'frontend/workshop_messages.html', {'sessions': sessions})
    return render(request, 'frontend/workshop_messages.html', {'sessions': sessions}) # Reuse or change as needed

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
    user = request.user
    profile, created = UserProfile.objects.get_or_create(user=user)
    
    if request.method == 'POST':
        user.first_name = request.POST.get('full_name')
        user.email = request.POST.get('email')
        user.save()
        
        profile.phone = request.POST.get('phone')
        profile.address = request.POST.get('address')
        
        if request.FILES.get('profile_pic'):
            profile.profile_pic = request.FILES.get('profile_pic')
            
        profile.save()
        messages.success(request, "Profile updated!")
        return redirect('profile')
        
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
        vehicle = request.POST.get('vehicle_brand')
        model = request.POST.get('vehicle_model')
        problem = request.POST.get('problem_description')
        image = request.FILES.get('vehicle_image')
        lat = request.POST.get('latitude')
        lng = request.POST.get('longitude')
        
        # Convert coordinates safely
        lat_val = float(lat) if lat and lat.strip() else None
        lng_val = float(lng) if lng and lng.strip() else None
        
        ServiceRequest.objects.create(
            customer=request.user, 
            vehicle_name=f"{vehicle} {model}", 
            problem_description=problem, 
            image=image, 
            latitude=lat_val, 
            longitude=lng_val
        )
        messages.success(request, "Posted successfully!"); return redirect('customer_dashboard')
    return render(request, 'frontend/post_repair.html')

def workshop_signup(request):
    if request.method == 'POST':
        email = request.POST.get('email')
        if User.objects.filter(email=email).exists():
            messages.error(request, "Email already exists!"); return redirect('workshop_login')
        try:
            user = User.objects.create_user(username=email, email=email, password=request.POST.get('password'))
            WorkshopProfile.objects.create(
                user=user, 
                shop_name=request.POST.get('shop_name'), 
                owner_name=request.POST.get('owner_name'), 
                cnic=request.POST.get('cnic'), 
                license_number=request.POST.get('license_num'), 
                phone=request.POST.get('phone'),
                is_verified=False
            )
            messages.success(request, "Registration successful! Your account is pending administrator approval.")
            return redirect('workshop_login')
        except Exception as e:
            messages.error(request, f"Error: {e}"); return redirect('workshop_login')
    return redirect('workshop_login')

def workshop_login(request) :
    if request.method == 'POST':
        user = authenticate(request, username=request.POST.get('login_email'), password=request.POST.get('login_password'))
        if user is not None and hasattr(user, 'workshop_profile'):
            if not user.workshop_profile.is_verified:
                messages.error(request, "Account Pending: Your registration is still under review by the CarFixer Admin.")
                return redirect('workshop_login')
            login(request, user); return redirect('workshop_dashboard')
        messages.error(request, "Invalid credentials!"); return redirect('workshop_login')
    return redirect('workshop_login')

def workshop_auth_page(request): return render(request, 'frontend/workshop_auth.html')
def services_page(request): return render(request, 'frontend/services.html')
def help_page(request): return render(request, 'frontend/help.html')
@login_required(login_url='workshop_login')
def workshop_jobs_page(request): 
    profile = request.user.workshop_profile
    active_jobs = ServiceRequest.objects.filter(assigned_workshop=profile, status='Accepted').order_by('-created_at')
    completed_jobs = ServiceRequest.objects.filter(assigned_workshop=profile, status='Completed').order_by('-created_at')
    return render(request, 'frontend/workshop_jobs.html', {
        'active_jobs': active_jobs, 
        'completed_jobs': completed_jobs,
        'profile': profile
    })

@login_required(login_url='workshop_login')
def complete_job(request, request_id):
    if request.method == 'POST':
        service_request = get_object_or_404(ServiceRequest, id=request_id, assigned_workshop=request.user.workshop_profile)
        final_price = request.POST.get('final_price')
        service_request.status = 'Completed'
        service_request.final_price = float(final_price) if final_price else 0
        service_request.save()
        
        Notification.objects.create(
            user=service_request.customer,
            message=f"Job Completed: {service_request.vehicle_name} has been marked as completed. Total: PKR {final_price}."
        )
        messages.success(request, f"Job for {service_request.vehicle_name} marked as completed.")
        return redirect('workshop_jobs')
    return redirect('workshop_jobs')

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

import csv
from datetime import datetime, timedelta
from django.utils import timezone
from django.http import HttpResponse
from xhtml2pdf import pisa
from django.template.loader import get_template

@staff_member_required
def admin_dashboard(request):
    # Stats
    active_requests = ServiceRequest.objects.exclude(status='Completed').count()
    total_users = User.objects.count()
    verified_workshops = WorkshopProfile.objects.filter(is_verified=True).count()
    
    # Monthly Revenue (Approved payments in current month)
    today = timezone.now()
    start_of_month = today.replace(day=1, hour=0, minute=0, second=0, microsecond=0)
    monthly_revenue = ServiceRequest.objects.filter(
        payment_status='Approved', 
        created_at__gte=start_of_month
    ).aggregate(Sum('final_price'))['final_price__sum'] or 0
    
    # Recent Activity (Latest notifications/logs)
    recent_activity = Notification.objects.all().order_by('-created_at')[:8]
    
    # Trend Data (Last 7 Days)
    labels = []
    data = []
    for i in range(6, -1, -1):
        day = today - timedelta(days=i)
        labels.append(day.strftime('%a'))
        count = ServiceRequest.objects.filter(created_at__date=day.date()).count()
        data.append(count)
        
    avg_daily_load = sum(data) / 7 if data else 0
        
    return render(request, 'frontend/admin_dashboard.html', {
        'active_requests': active_requests, 
        'total_users': total_users,
        'verified_workshops': verified_workshops,
        'monthly_revenue': monthly_revenue,
        'recent_activity': recent_activity,
        'chart_labels': labels,
        'chart_data': data,
        'avg_daily_load': avg_daily_load
    })

@staff_member_required
def export_pdf_report(request):
    active_requests = ServiceRequest.objects.exclude(status='Completed').count()
    total_users = User.objects.count()
    verified_workshops = WorkshopProfile.objects.filter(is_verified=True).count()
    revenue = ServiceRequest.objects.filter(payment_status='Approved').aggregate(Sum('final_price'))['final_price__sum'] or 0
    
    template_path = 'frontend/admin_dashboard.html' # Or a specific report template
    context = {
        'active_requests': active_requests,
        'total_users': total_users,
        'active_workshops': active_workshops,
        'monthly_revenue': revenue,
        'report_date': datetime.now()
    }
    
    response = HttpResponse(content_type='application/pdf')
    response['Content-Disposition'] = 'attachment; filename="carfixer_system_report.pdf"'
    
    template = get_template(template_path)
    html = template.render(context)
    
    pisa_status = pisa.CreatePDF(html, dest=response)
    if pisa_status.err:
        return HttpResponse('We had some errors <pre>' + html + '</pre>')
    return response

@staff_member_required
def export_system_report(request):
    response = HttpResponse(content_type='text/csv')
    response['Content-Disposition'] = 'attachment; filename="carfixer_operational_report.csv"'
    
    writer = csv.writer(response)
    writer.writerow(['ID', 'Vehicle', 'Customer', 'Workshop', 'Status', 'Price', 'Payment', 'Date'])
    
    requests = ServiceRequest.objects.all().order_by('-created_at')
    for req in requests:
        writer.writerow([
            req.id, 
            req.vehicle_name, 
            req.customer.email, 
            req.assigned_workshop.shop_name if req.assigned_workshop else 'N/A', 
            req.status, 
            req.final_price or 0, 
            req.payment_status, 
            req.created_at.strftime('%Y-%m-%d %H:%M')
        ])
        
    return response

@staff_member_required
def admin_service_requests(request):
    status_filter = request.GET.get('status')
    workshop_filter = request.GET.get('workshop')
    
    requests = ServiceRequest.objects.all().order_by('-created_at')
    
    if status_filter:
        requests = requests.filter(status=status_filter)
    if workshop_filter:
        requests = requests.filter(assigned_workshop_id=workshop_filter)
        
    workshops = WorkshopProfile.objects.all()
    return render(request, 'frontend/admin_service_requests.html', {
        'requests': requests, 
        'workshops': workshops,
        'selected_status': status_filter,
        'selected_workshop': workshop_filter
    })

@staff_member_required
def admin_approve_payment(request, request_id):
    if request.method == 'POST':
        service_request = get_object_or_404(ServiceRequest, id=request_id)
        service_request.payment_status = 'Approved'
        service_request.save()
        messages.success(request, f"Payment for {service_request.vehicle_name} approved!")
    return redirect('admin_service_requests')

@staff_member_required
def admin_assign_workshop(request, request_id):
    if request.method == 'POST':
        workshop_id = request.POST.get('workshop_id')
        service_request = get_object_or_404(ServiceRequest, id=request_id)
        workshop = get_object_or_404(WorkshopProfile, id=workshop_id)
        
        service_request.assigned_workshop = workshop
        if service_request.status == 'Pending':
            service_request.status = 'Accepted'
        service_request.save()
        
        Notification.objects.create(
            user=service_request.customer,
            message=f"Admin assigned {workshop.shop_name} to your request for {service_request.vehicle_name}."
        )
        messages.success(request, f"Workshop {workshop.shop_name} assigned to {service_request.vehicle_name}!")
    return redirect('admin_service_requests')

@staff_member_required
def admin_delete_request(request, request_id):
    if request.method == 'POST':
        service_request = get_object_or_404(ServiceRequest, id=request_id)
        vehicle = service_request.vehicle_name
        service_request.delete()
        messages.success(request, f"Service request for {vehicle} deleted successfully.")
    return redirect('admin_service_requests')

@staff_member_required
def admin_workshops(request):
    all_workshops = WorkshopProfile.objects.all().order_by('-created_at')
    pending = all_workshops.filter(is_verified=False)
    active = all_workshops.filter(is_verified=True)
    return render(request, 'frontend/admin_workshops.html', {'pending_workshops': pending, 'active_workshops': active})

@staff_member_required
def admin_approve_workshop(request, workshop_id):
    workshop = get_object_or_404(WorkshopProfile, id=workshop_id)
    workshop.is_verified = True
    workshop.save()
    
    Notification.objects.create(
        user=workshop.user,
        message="Account Approved: Your workshop has been verified! You can now login and start bidding."
    )
    
    messages.success(request, f"Workshop {workshop.shop_name} approved.")
    return redirect('admin_workshops')

@staff_member_required
def admin_reject_workshop(request, workshop_id):
    workshop = get_object_or_404(WorkshopProfile, id=workshop_id)
    user = workshop.user
    shop_name = workshop.shop_name
    workshop.delete()
    user.delete()
    messages.success(request, f"Workshop {shop_name} rejected and removed.")
    return redirect('admin_workshops')

@staff_member_required
def admin_add_workshop(request):
    if request.method == 'POST':
        email = request.POST.get('email')
        if User.objects.filter(email=email).exists():
            messages.error(request, "User with this email already exists.")
            return redirect('admin_workshops')
            
        user = User.objects.create_user(username=email, email=email, password='TemporaryPassword123')
        WorkshopProfile.objects.create(
            user=user,
            shop_name=request.POST.get('shop_name'),
            owner_name=request.POST.get('owner_name'),
            phone=request.POST.get('phone'),
            expertise=request.POST.get('expertise'),
            is_verified=True
        )
        messages.success(request, f"Workshop {request.POST.get('shop_name')} added manually.")
    return redirect('admin_workshops')
@staff_member_required
def admin_users(request):
    search_query = request.GET.get('search', '')
    users = User.objects.all().order_by('-date_joined')
    
    if search_query:
        users = users.filter(
            Q(username__icontains=search_query) | 
            Q(email__icontains=search_query) |
            Q(first_name__icontains=search_query) |
            Q(last_name__icontains=search_query)
        )
        
    return render(request, 'frontend/admin_users.html', {
        'users': users,
        'search_query': search_query
    })

@staff_member_required
def admin_delete_user(request, user_id):
    if request.method == 'POST':
        target_user = get_object_or_404(User, id=user_id)
        if not target_user.is_staff: # Prevent deleting admins
            name = target_user.username
            target_user.delete()
            messages.success(request, f"User {name} has been removed.")
        else:
            messages.error(request, "Administrator accounts cannot be removed from this interface.")
    return redirect('admin_users')
@staff_member_required
def admin_add_user(request):
    if request.method == 'POST':
        username = request.POST.get('username')
        email = request.POST.get('email')
        password = request.POST.get('password')
        role = request.POST.get('role')
        
        if User.objects.filter(username=username).exists():
            messages.error(request, "Username already exists.")
            return redirect('admin_users')
            
        new_user = User.objects.create_user(username=username, email=email, password=password)
        
        if role == 'Admin':
            new_user.is_staff = True
            new_user.save()
            messages.success(request, f"Administrator {username} created.")
        elif role == 'Workshop':
            # Create basic profile
            WorkshopProfile.objects.create(
                user=new_user,
                shop_name=request.POST.get('shop_name', f"{username}'s Shop"),
                owner_name=request.POST.get('owner_name', username),
                cnic=f"MANUAL-{new_user.id}", # Placeholder for manual add
                license_number=f"LIC-{new_user.id}", # Placeholder
                is_verified=True # Admin added workshops are verified by default
            )
            messages.success(request, f"Workshop owner {username} created.")
        else: # Customer
            UserProfile.objects.create(user=new_user)
            messages.success(request, f"Customer {username} created.")
            
    return redirect('admin_users')
