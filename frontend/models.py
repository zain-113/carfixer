from django.db import models
from django.contrib.auth.models import User
from cloudinary.models import CloudinaryField

class UserProfile(models.Model):
    user = models.OneToOneField(User, on_delete=models.CASCADE, related_name='user_profile')
    profile_pic = CloudinaryField('image', folder='carfixer_media', null=True, blank=True)
    phone = models.CharField(max_length=15, null=True, blank=True)
    address = models.TextField(null=True, blank=True)
    
    def __str__(self):
        return self.user.username

class WorkshopProfile(models.Model):
    user = models.OneToOneField(User, on_delete=models.CASCADE, related_name='workshop_profile')
    shop_name = models.CharField(max_length=255)
    owner_name = models.CharField(max_length=255)
    cnic = models.CharField(max_length=15, unique=True)
    license_number = models.CharField(max_length=50, unique=True)
    phone = models.CharField(max_length=15)
    expertise = models.CharField(max_length=255, null=True, blank=True)
    is_verified = models.BooleanField(default=False)
    
    latitude = models.FloatField(null=True, blank=True)
    longitude = models.FloatField(null=True, blank=True)
    
    profile_pic = CloudinaryField('image', folder='carfixer_media', null=True, blank=True)
    shop_photo_1 = CloudinaryField('image', folder='carfixer_media', null=True, blank=True)
    shop_photo_2 = CloudinaryField('image', folder='carfixer_media', null=True, blank=True)
    shop_photo_3 = CloudinaryField('image', folder='carfixer_media', null=True, blank=True)
    
    created_at = models.DateTimeField(auto_now_add=True)

    def __str__(self):
        return self.shop_name

class ServiceRequest(models.Model):
    STATUS_CHOICES = [
        ('Pending', 'Pending'),
        ('Bidding', 'Bidding'),
        ('Accepted', 'Accepted'),
        ('In Progress', 'In Progress'),
        ('Completed', 'Completed'),
        ('Cancelled', 'Cancelled'),
    ]
    PAYMENT_CHOICES = [
        ('Pending', 'Pending'),
        ('Approved', 'Approved'),
    ]
    customer = models.ForeignKey(User, on_delete=models.CASCADE, related_name='service_requests')
    vehicle_name = models.CharField(max_length=255)
    problem_description = models.TextField()
    image = CloudinaryField('image', folder='carfixer_media', null=True, blank=True)
    status = models.CharField(max_length=50, choices=STATUS_CHOICES, default='Pending')
    payment_status = models.CharField(max_length=20, choices=PAYMENT_CHOICES, default='Pending')
    
    latitude = models.FloatField(null=True, blank=True)
    longitude = models.FloatField(null=True, blank=True)
    
    assigned_workshop = models.ForeignKey(WorkshopProfile, on_delete=models.SET_NULL, null=True, blank=True, related_name='assigned_jobs')
    final_price = models.DecimalField(max_digits=10, decimal_places=2, null=True, blank=True)
    
    created_at = models.DateTimeField(auto_now_add=True)

    def __str__(self):
        return f"{self.vehicle_name} - {self.customer.username}"

class Bid(models.Model):
    BID_STATUS = [
        ('Pending', 'Pending'),
        ('Accepted', 'Accepted'),
        ('Rejected', 'Rejected'),
    ]
    workshop = models.ForeignKey(WorkshopProfile, on_delete=models.CASCADE, related_name='bids')
    request = models.ForeignKey(ServiceRequest, on_delete=models.CASCADE, related_name='bids')
    price = models.DecimalField(max_digits=10, decimal_places=2)
    estimated_time = models.CharField(max_length=100, null=True, blank=True)
    message = models.TextField(null=True, blank=True)
    status = models.CharField(max_length=20, choices=BID_STATUS, default='Pending')
    created_at = models.DateTimeField(auto_now_add=True)

    def __str__(self):
        return f"{self.workshop.shop_name} - {self.price}"

class ChatMessage(models.Model):
    sender = models.ForeignKey(User, on_delete=models.CASCADE, related_name='sent_messages')
    receiver = models.ForeignKey(User, on_delete=models.CASCADE, related_name='received_messages')
    service_request = models.ForeignKey(ServiceRequest, on_delete=models.CASCADE, related_name='chats')
    message_text = models.TextField()
    is_read = models.BooleanField(default=False)
    timestamp = models.DateTimeField(auto_now_add=True)

    def __str__(self):
        return f"Chat for {self.service_request.vehicle_name}: {self.sender.username} to {self.receiver.username}"

class Notification(models.Model):
    user = models.ForeignKey(User, on_delete=models.CASCADE, related_name='notifications')
    message = models.TextField()
    is_read = models.BooleanField(default=False)
    created_at = models.DateTimeField(auto_now_add=True)

    def __str__(self):
        return f"Notification for {self.user.username}: {self.message[:20]}"
