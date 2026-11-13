"""Đăng nhập (FR-01, FR-02): Cognito user pool, đăng ký bằng email, hai nhóm teacher và student.

Học sinh tự đăng ký; gán nhóm teacher làm tay trên Console (SRS 6.6: không có API quản trị).
"""

import aws_cdk as cdk
from aws_cdk import aws_cognito as cognito
from constructs import Construct

from .config import CONFIG


class AuthStack(cdk.Stack):
    def __init__(self, scope: Construct, construct_id: str, **kwargs) -> None:
        super().__init__(scope, construct_id, **kwargs)

        is_dev = CONFIG.stage == "dev"

        self.user_pool = cognito.UserPool(
            self, "Users",
            user_pool_name=CONFIG.name_prefix,
            self_sign_up_enabled=True,
            sign_in_aliases=cognito.SignInAliases(email=True),
            auto_verify=cognito.AutoVerifiedAttrs(email=True),
            standard_attributes=cognito.StandardAttributes(fullname=cognito.StandardAttribute(required=True, mutable=True)),
            password_policy=cognito.PasswordPolicy(min_length=8, require_digits=True, require_lowercase=True,
                                                   require_uppercase=False, require_symbols=False),
            account_recovery=cognito.AccountRecovery.EMAIL_ONLY,
            removal_policy=cdk.RemovalPolicy.RETAIN if is_dev else cdk.RemovalPolicy.DESTROY,
        )
        for name, desc in (("teacher", "Giao vien: tao lop, tao buoi, phat"), ("student", "Hoc sinh: ghi danh, xem, hoi")):
            cognito.CfnUserPoolGroup(self, f"Group{name.title()}", user_pool_id=self.user_pool.user_pool_id,
                                     group_name=name, description=desc)

        self.web_client = self.user_pool.add_client(
            "Web",
            user_pool_client_name="syncstream-web" if is_dev else f"{CONFIG.name_prefix}-web",
            generate_secret=False,
            auth_flows=cognito.AuthFlow(user_srp=True, user_password=True),
            access_token_validity=cdk.Duration.hours(1),
            id_token_validity=cdk.Duration.hours(1),
            refresh_token_validity=cdk.Duration.days(30),
            prevent_user_existence_errors=True,
        )

        cdk.CfnOutput(self, "UserPoolId", value=self.user_pool.user_pool_id)
        cdk.CfnOutput(self, "WebClientId", value=self.web_client.user_pool_client_id)
