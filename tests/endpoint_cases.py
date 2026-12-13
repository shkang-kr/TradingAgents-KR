# Copyright 2026 TradingAgents Web contributors
# SPDX-License-Identifier: Apache-2.0
"""Shared Bedrock endpoint policy cases for Python and the compiled engine."""

ACCEPTED_ENDPOINTS = (
    "https://bedrock-runtime.us-east-1.amazonaws.com/openai/v1",
    "https://bedrock-runtime.ap-northeast-2.amazonaws.com/openai/v1/",
    "https://bedrock-mantle.us-east-1.api.aws/v1",
    "https://bedrock-mantle.eu-west-3.api.aws/v1/",
)

REJECTED_ENDPOINTS = (
    "http://bedrock-runtime.us-east-1.amazonaws.com/openai/v1",
    "ftp://bedrock-runtime.us-east-1.amazonaws.com/openai/v1",
    "https://user@bedrock-runtime.us-east-1.amazonaws.com/openai/v1",
    "https://user:pass@bedrock-runtime.us-east-1.amazonaws.com/openai/v1",
    "https://bedrock-runtime.us-east-1.amazonaws.com:443/openai/v1",
    "https://bedrock-runtime.us-east-1.amazonaws.com:8443/openai/v1",
    "https://BEDROCK-RUNTIME.us-east-1.amazonaws.com/openai/v1",
    "https://bedrock-runtime.us-east-1.amazonaws.com/%6fpenai/v1",
    "https://bedrock-runtime.us-east-1.amazonaws.com/openai/v1?mode=test",
    "https://bedrock-runtime.us-east-1.amazonaws.com/openai/v1#fragment",
    "https://bedrock-runtime.us-east-1.amazonaws.com/",
    "https://bedrock-runtime.us-east-1.amazonaws.com/openai",
    "https://bedrock-runtime.us-east-1.amazonaws.com/openai/v1/responses",
    "https://bedrock-runtime.s3.amazonaws.com/openai/v1",
    "https://bedrock-runtime.us.east-1.amazonaws.com/openai/v1",
    "https://bedrock-runtime.us-east-1.amazonaws.com.evil.example/openai/v1",
    "https://evil-bedrock-runtime.us-east-1.amazonaws.com/openai/v1",
    "https://bedrock-runtime.us-east-1.amazonaws.com./openai/v1",
    "https://s3.us-east-1.amazonaws.com/openai/v1",
    "https://bedrock.us-east-1.amazonaws.com/openai/v1",
    "https://bedrock-mantle.us-east-1.amazonaws.com/v1",
    "https://bedrock-mantle.us-east-1.api.aws/openai/v1",
    "https://bedrock-mantle.us.east-1.api.aws/v1",
    "https://bedrock-mantle.us-east-1.api.aws.evil.example/v1",
    "https://bedrock-mantle.us-east-1.api.aws:443/v1",
    "https://bedrock-mantle.us-east-1.api.aws/v1?mode=test",
    "https://bedrock-mantle.us-east-1.api.aws/v1#fragment",
    "http://127.0.0.1:8766",
    "http://localhost:8766",
    "https://example.com/openai/v1",
)
