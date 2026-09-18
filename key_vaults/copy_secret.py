#!/usr/bin/env -S uv run --script
# /// script
# requires-python = ">=3.10"
# dependencies = [
#   "azure-identity",
#   "azure-keyvault-secrets",
# ]
# ///
"""Copies a secret, either to a new name within the same key vault or
to another key vault.

Press Enter at the destination key vault prompt to copy within the
source key vault. When copying to a different key vault, the
destination secret name defaults to the source secret name.
"""

from azure.identity import DefaultAzureCredential

import kv_common as kv


def main():
    source_vault = kv.prompt("Source key vault")
    source_name = kv.prompt("Source secret name")
    target_vault = kv.prompt("Destination key vault", default=source_vault)
    within_same_vault = kv.same_vault(source_vault, target_vault)
    target_name = kv.prompt(
        "Destination secret name",
        default=None if within_same_vault else source_name)

    if within_same_vault and kv.same_secret_name(source_name, target_name):
        raise kv.SecretScriptError(
            "The source and destination are the same secret. Nothing to do.")

    credential = DefaultAzureCredential()
    source_client = kv.secret_client(source_vault, credential)
    if within_same_vault:
        target_client = source_client
    else:
        target_client = kv.secret_client(target_vault, credential)

    kv.copy_secret(source_client, source_name, target_client, target_name)

    print(f"Copied secret '{source_name}' in key vault '{source_vault}' to "
          f"secret '{target_name}' in key vault '{target_vault}'.")
    print(kv.COPY_NOTE)


if __name__ == "__main__":
    kv.run(main)
