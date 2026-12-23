---
tags: Data Infrastructure
description: Connect to Amazon Web Services (AWS) for cloud storage, databases, compute, AI/ML, and more.
---
# AWS Integration

Use the AWS connection to read S3 objects, query DynamoDB tables or call other AWS services through `boto3`. The connection uses one set of credentials. Its permissions determine what apps using that connection can do.

## Step 1: Obtain AWS Credentials

1. Log in to the [AWS Console](https://console.aws.amazon.com/).

2. In **IAM → Users**, select a user or choose **Create user**. In **Permissions**, grant access only to the resources and operations the app needs.

   For example, this policy lets an app list and read files in one bucket and read items from one DynamoDB table. Replace the bucket name, region, account ID and table name with your own values.

   ```json
   {
     "Version": "2012-10-17",
     "Statement": [
       {
         "Effect": "Allow",
         "Action": "s3:ListBucket",
         "Resource": "arn:aws:s3:::YOUR_BUCKET_NAME"
       },
       {
         "Effect": "Allow",
         "Action": "s3:GetObject",
         "Resource": "arn:aws:s3:::YOUR_BUCKET_NAME/*"
       },
       {
         "Effect": "Allow",
         "Action": ["dynamodb:GetItem", "dynamodb:Query"],
         "Resource": "arn:aws:dynamodb:YOUR_REGION:YOUR_ACCOUNT_ID:table/YOUR_TABLE_NAME"
       }
     ]
   }
   ```

3. **Generate access keys:**
   - Open the user, select the **Security credentials** tab, and under **Access keys** click **Create access key**.
   - Choose **Application running outside AWS** as the use case, click **Next**, then **Create access key**.
   - Copy the **Access key ID** and **Secret access key** (or click **Download .csv file**). The secret is shown only once.

## Step 2: Connect the integration to your project

1. Open **Data & integrations → Explore** and select **AWS**.
2. Enter your **Access key ID** and **Secret access key**.
3. The default **Region** is `us-east-1`. To use a different region, select **Override** and enter it, for example `eu-west-1`.
4. **(Optional)** Enter an **Endpoint URL** if using S3-compatible services. Use an endpoint reachable from both the preview and the deployed app.
   - **MinIO:** your MinIO server's public URL
   - **Cloudflare R2:** `https://<account-id>.r2.cloudflarestorage.com`
   - **DigitalOcean Spaces:** `https://<region>.digitaloceanspaces.com`
   - Leave blank for standard AWS services.
5. Select **Connect** to save the connection. Enable the saved connection in the app that will use it.

## Test access

In the app's thread, ask the agent to read one known object or look up a single item by key. For example, replace the bucket and key in this request.

```text
Using the AWS connection, read s3://my-bucket/reports/deliveries.csv.
Show me the column names and first two rows. Leave the file unchanged.
```

Where [Data Explorer](/docs/ai/features/data-explorer/#read-and-change-records) is available, open **Explorer** to browse S3 buckets and DynamoDB tables. Listing all buckets or tables requires additional permissions beyond the example policy. If the list is empty, try a read by name before changing the policy.

Check the region and resource names if a read fails. For regional availability, see the [AWS Regional Services List](https://aws.amazon.com/about-aws/global-infrastructure/regional-product-services/).
