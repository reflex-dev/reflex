---
tags: AI
description: Run image detection, classification, or segmentation with a hosted Roboflow model.
---

# Roboflow

Pass a still image to Roboflow and use the predictions in your app. This connection accepts image inputs only.

## Get the model details

1. In [Roboflow settings](https://app.roboflow.com/settings/api), open **API Keys** and copy the **Private API Key**. The publishable key beginning with `rf_` cannot authenticate this connection.
2. In Roboflow, open or create an image processing pipeline under **Workflows**. Give it an image input, test it with a sample image, and publish it.
3. Select **Use** and choose the hosted **API** option. Copy `workspace_name` and `workflow_id` from the example.

## Connect Roboflow

In your project, open **Data & integrations → Explore → Roboflow**. Complete the fields using values from the same Roboflow workspace.

| Field in Reflex | Value from Roboflow |
| --- | --- |
| **API key** | Private API Key |
| **Workspace name** | `workspace_name` from the example |
| **Workflow ID** | `workflow_id` from the example |

Select **Connect** and enable the connection in your app.

## Check a prediction

Ask the agent to add an image upload and display the response. In **Preview**, upload the same image you tested in Roboflow and compare the labels. If the request returns no predictions, verify the published ID and the input name in the hosted API example.
