# StreamYard video sync Lambda

Each invocation uploads one recording, oldest missing object first, to `s3://cedar-mountain-podcast-dev-podcast-files/videos-news/` and rewrites matching `https://streamyard.com/{mediaId}` links on the WordPress site. A full library does not fit in one invocation: Lambda stops at 15 minutes, and each file is a few hundred megabytes. The schedule runs every 30 minutes and stays disabled until you turn it on.

There is no confirmation prompt. `--confirm` is for the local script only.

## What Terraform creates

- Lambda `streamyard-video-sync` (Python 3.12, 2048 MB, 4 GB `/tmp`, 15 minute timeout, one concurrent run)
- IAM role that can list and write only `videos-news/*`, and read one secret
- Secrets Manager secret `streamyard-video-sync` with no value
- A disabled EventBridge rule, `rate(30 minutes)`
- CloudWatch logs kept for 30 days

The JWT and WordPress application password are not in Terraform state. boto3 is already in the Lambda runtime, so the zip is the two Python files.

## Setup

1. `terraform init` then `terraform apply` in this directory.
2. Store the secret. The JWT is the `jwt` cookie value. It expires about a month after you copy it, and this function will start returning 401 until you replace it.

```bash
aws secretsmanager put-secret-value \
  --secret-id streamyard-video-sync \
  --secret-string '{"STREAMYARD_JWT":"...","WORDPRESS_USER":"...","WORDPRESS_APP_PASSWORD":"..."}'
```

3. Invoke once and read `response.json`:

```bash
aws lambda invoke --function-name streamyard-video-sync \
  --cli-binary-format raw-in-base64-out --payload '{}' response.json
```

`{"action":"caught_up"}` means every recording is already in the bucket. To retry a WordPress link for one recording that is already uploaded:

```bash
aws lambda invoke --function-name streamyard-video-sync \
  --cli-binary-format raw-in-base64-out \
  --payload '{"mediaId":"b89ybwuw3had"}' response.json
```

4. Set `enable_schedule = true` and apply again when the secret works.

A missing WordPress link is still success. Live `streamyard.com/watch/...` links are not changed. State is in `canteen-podcast-terraform-state-1757557742` under `streamyard-video-sync/terraform.tfstate`.
