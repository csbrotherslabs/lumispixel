from django.urls import path
from apps.social_previews.gallery_passwords import unlock
from apps.social_previews.views import image as social_image

from .navigation import gallery_account
from .photo_sharing import export_photo
from . import deletion_requests, deletion_review, deletion_ui
from . import access_views, account_views, download_views, invitation_views, ownership_views, views

app_name = "galleries"

urlpatterns = [
    path("g/<uuid:public_id>/unlock/", unlock, name="unlock_gallery"),
    path("account/navigation/", gallery_account, name="gallery_account"),
    path("g/<uuid:public_id>/social/<uuid:version>.jpg", social_image, name="social_preview"),
    path("invite/<int:gallery_id>/activity/", invitation_views.invitation_activity, name="invitation_activity"),
    path("my/invitations/<int:invitation_id>/asset-removal/", deletion_requests.request_gallery_deletion,
         {"assets": True}, name="request_asset_removal"),
    path("deletion/<int:request_id>/receipt/", deletion_ui.deletion_receipt, name="deletion_receipt"),
    path("invite/<uuid:public_id>/deletion/<int:request_id>/review/",
         deletion_review.review_gallery_deletion, name="review_gallery_deletion"),
    path("my/invitations/<int:invitation_id>/deletion/<int:request_id>/withdraw-consent/",
         deletion_requests.withdraw_deletion_consent, name="withdraw_deletion_consent"),
    path("my/invitations/<int:invitation_id>/deletion/<int:request_id>/decision/",
         deletion_requests.decide_gallery_deletion, name="decide_gallery_deletion"),
    path("my/invitations/<int:invitation_id>/deletion/", deletion_requests.request_gallery_deletion, name="request_gallery_deletion"),
    path("my/invitations/<int:invitation_id>/deletion/<int:request_id>/withdraw/", deletion_requests.withdraw_gallery_deletion, name="withdraw_gallery_deletion"),
    path("my/invitations/<int:invitation_id>/relinquishment/<int:request_id>/withdraw/", ownership_views.withdraw_ownership_relinquishment, name="withdraw_ownership_relinquishment"),
    path("invite/<int:gallery_id>/ownership/<int:request_id>/review/", ownership_views.review_ownership_relinquishment, name="review_ownership_relinquishment"),
    path("my/invitations/<int:invitation_id>/propose-transfer/", ownership_views.propose_ownership_transfer, name="propose_ownership_transfer"),
    path("my/invitations/<int:invitation_id>/transfer/<int:transfer_id>/respond/", ownership_views.respond_ownership_transfer, name="respond_ownership_transfer"),
    path("my/invitations/<int:invitation_id>/relinquish-ownership/", ownership_views.request_ownership_relinquishment, name="request_ownership_relinquishment"),
    path("my/invitations/<int:invitation_id>/remove-access/", ownership_views.remove_personal_access, name="remove_personal_access"),
    path("invite/<int:gallery_id>/ownership/", ownership_views.ownership_roster, name="ownership_roster"),
    path("invite/<int:gallery_id>/<int:invitation_id>/nominate-owner/", ownership_views.nominate_owner, name="nominate_owner"),
    path("my/invitations/<int:invitation_id>/ownership/", ownership_views.ownership_review, name="ownership_review"),
    path("my/invitations/<int:invitation_id>/ownership/respond/", ownership_views.respond_ownership, name="respond_ownership"),
    path("g/<uuid:public_id>/photos/<int:photo_id>/owner/favorite/", views.owner_gallery_favorite, name="owner_gallery_favorite"),
    path("g/<uuid:public_id>/photos/<int:photo_id>/owner/comment/", views.owner_gallery_comment, name="owner_gallery_comment"),
    path("g/<uuid:public_id>/photos/<int:photo_id>/owner/comment-like/", views.owner_gallery_comment_like, name="owner_gallery_comment_like"),
    path("g/<uuid:public_id>/photos/<int:photo_id>/owner/comments/<int:comment_id>/delete/", views.owner_gallery_comment_delete, name="owner_gallery_comment_delete"),
    path("g/<uuid:public_id>/photos/<int:photo_id>/owner/share-photo/", export_photo, name="owner_gallery_share_photo"),
    path("g/<uuid:public_id>/photos/<int:photo_id>/owner/download/", views.owner_gallery_download, name="owner_gallery_download"),
    path("g/<uuid:public_id>/photos/<int:photo_id>/owner/download-original/", views.owner_gallery_download, {"original": True}, name="owner_gallery_download_original"),
    path("g/<uuid:public_id>/search/", access_views.public_semantic_results, name="public_semantic_results"),
    path("access/<str:token>/search/", access_views.invited_semantic_results, name="invited_semantic_results"),
    path("g/<uuid:public_id>/", access_views.stable_gallery_access, name="stable_gallery_access"),
    path("client-galleries/", views.client_galleries, name="client_galleries"),
    path("access/<str:token>/", access_views.client_gallery_access, name="client_gallery_access"),
    path("access/<str:token>/photos/<int:photo_id>/view/", views.record_photo_view, name="invited_photo_view"),
    path("g/<uuid:public_id>/photos/<int:photo_id>/view/", views.record_photo_view, name="public_photo_view"),
    path("access/<str:token>/photos/<int:photo_id>/media/", views.client_gallery_photo_media, name="client_gallery_photo_media"),
    path("access/<str:token>/photos/<int:photo_id>/favorite/", views.client_gallery_favorite, name="client_gallery_favorite"),
    path("access/<str:token>/photos/<int:photo_id>/comments/<int:comment_id>/delete/", views.client_gallery_comment_delete, name="client_gallery_comment_delete"),
    path("access/<str:token>/photos/<int:photo_id>/comment-like/", views.client_comment_like, name="client_comment_like"),
    path("access/<str:token>/photos/<int:photo_id>/comment/", views.client_gallery_comment, name="client_gallery_comment"),
    path("access/<str:token>/photos/<int:photo_id>/share-photo/", export_photo, name="client_gallery_share_photo"),
    path("access/<str:token>/photos/<int:photo_id>/download/", views.client_gallery_download, name="client_gallery_download"),
    path("access/<str:token>/photos/<int:photo_id>/download-original/", views.client_gallery_download_original, name="client_gallery_download_original"),
    path("access/<str:token>/download/", download_views.client_gallery_download_all, name="client_gallery_download_all"),
    path("access/<str:token>/share/", views.client_gallery_share, name="client_gallery_share"),
    path("access/<str:token>/prints/", views.client_gallery_print_store, name="client_gallery_print_store"),
    path("my/invitations/<int:invitation_id>/open/", account_views.client_account_gallery_access, name="client_account_gallery_access"),
    path("share-link/<int:gallery_id>/<int:invitation_id>/", views.issue_client_gallery_share_link, name="issue_client_gallery_share_link"),
    path("invite/<int:gallery_id>/send-saved/", invitation_views.send_saved_gallery_invitations, name="send_saved_gallery_invitations"),
    path("invite/<int:gallery_id>/", invitation_views.prepare_client_gallery_invitation, name="prepare_client_gallery_invitation"),
    path("invite/<int:gallery_id>/<int:invitation_id>/resend/", invitation_views.resend_client_gallery_invitation, name="resend_client_gallery_invitation"),
]
