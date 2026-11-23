import ipaddress

from marshmallow import Schema, fields, validate

ASSET_STATUSES = ("unknown", "healthy", "unhealthy")
CHECK_STATUSES = ("queued", "running", "succeeded", "failed")

_name = validate.Length(min=1, max=80)
_port = validate.Range(min=1, max=65535)


class IPAddressString(fields.String):
    """Validates an IPv4/IPv6 address but keeps it as a normalised string."""

    default_error_messages = {"invalid_ip": "Not a valid IP address."}

    def _deserialize(self, value, attr, data, **kwargs):
        raw = super()._deserialize(value, attr, data, **kwargs)
        try:
            return ipaddress.ip_address(raw.strip()).compressed
        except ValueError as error:
            raise self.make_error("invalid_ip") from error


# ---- Plain schemas (no nesting, used inside other schemas) ----------------


class PlainEnvironmentSchema(Schema):
    id = fields.Int(dump_only=True)
    name = fields.Str(required=True, validate=_name)
    region = fields.Str(validate=validate.Length(max=80), allow_none=True)
    description = fields.Str(validate=validate.Length(max=255), allow_none=True)


class PlainAssetSchema(Schema):
    id = fields.Int(dump_only=True)
    hostname = fields.Str(required=True, validate=validate.Length(min=1, max=255))
    ip_address = IPAddressString(required=True)
    port = fields.Int(load_default=22, validate=_port)
    os = fields.Str(validate=validate.Length(max=80), allow_none=True)
    status = fields.Str(dump_only=True)
    last_checked_at = fields.DateTime(dump_only=True)


class PlainLabelSchema(Schema):
    id = fields.Int(dump_only=True)
    name = fields.Str(required=True, validate=_name)


class PlainHealthCheckSchema(Schema):
    id = fields.Int(dump_only=True)
    asset_id = fields.Int(dump_only=True)
    rq_job_id = fields.Str(dump_only=True)
    status = fields.Str(dump_only=True)
    latency_ms = fields.Float(dump_only=True)
    detail = fields.Str(dump_only=True)
    requested_by = fields.Int(dump_only=True)
    created_at = fields.DateTime(dump_only=True)
    started_at = fields.DateTime(dump_only=True)
    finished_at = fields.DateTime(dump_only=True)


# ---- Full schemas ---------------------------------------------------------


class AssetSchema(PlainAssetSchema):
    environment_id = fields.Int(required=True, load_only=True)
    environment = fields.Nested(PlainEnvironmentSchema(), dump_only=True)
    labels = fields.List(fields.Nested(PlainLabelSchema()), dump_only=True)


class AssetUpdateSchema(Schema):
    hostname = fields.Str(validate=validate.Length(min=1, max=255))
    ip_address = IPAddressString()
    port = fields.Int(validate=_port)
    os = fields.Str(validate=validate.Length(max=80), allow_none=True)
    environment_id = fields.Int()


class AssetQuerySchema(Schema):
    status = fields.Str(validate=validate.OneOf(ASSET_STATUSES))
    hostname = fields.Str()
    environment_id = fields.Int()


class EnvironmentSchema(PlainEnvironmentSchema):
    assets = fields.List(fields.Nested(PlainAssetSchema()), dump_only=True)
    labels = fields.List(fields.Nested(PlainLabelSchema()), dump_only=True)


class LabelSchema(PlainLabelSchema):
    environment_id = fields.Int(dump_only=True)
    environment = fields.Nested(PlainEnvironmentSchema(), dump_only=True)
    assets = fields.List(fields.Nested(PlainAssetSchema()), dump_only=True)


class LabelAndAssetSchema(Schema):
    message = fields.Str()
    asset = fields.Nested(AssetSchema)
    label = fields.Nested(LabelSchema)


class HealthCheckSchema(PlainHealthCheckSchema):
    asset = fields.Nested(PlainAssetSchema(), dump_only=True)


class HealthCheckBatchSchema(Schema):
    message = fields.Str()
    checks = fields.List(fields.Nested(PlainHealthCheckSchema()))


# ---- Users / auth ---------------------------------------------------------


class UserSchema(Schema):
    id = fields.Int(dump_only=True)
    username = fields.Str(required=True, validate=validate.Length(min=3, max=80))
    password = fields.Str(
        required=True, load_only=True, validate=validate.Length(min=8, max=128)
    )
    is_admin = fields.Bool(dump_only=True)


class LoginSchema(Schema):
    # No length rules on login so we don't leak password policy details.
    username = fields.Str(required=True)
    password = fields.Str(required=True, load_only=True)


class TokenSchema(Schema):
    access_token = fields.Str()
    refresh_token = fields.Str()


class MessageSchema(Schema):
    message = fields.Str()
