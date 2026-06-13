import logging
import os
from typing import Any, Dict

logger = logging.getLogger(__name__)


def handle_initial(notification_data: Dict[str, Any]) -> Dict[str, Any]:
    """
    Handle the INITIAL state (Step 1) of the SCI App2App integration.

    Extracts facilitatorUrl from receiverTenant.configuration, builds
    bi-directional oauth2ResourceIndicator configuration.
    """
    receiver = notification_data.get("receiverTenant", {})
    receiver_config = receiver.get("configuration") or {}

    facilitator_url = receiver_config.get("facilitatorUrl")
    if not facilitator_url:
        raise ValueError(
            "receiverTenant.configuration.facilitatorUrl is required "
            "for SCI App2App integration"
        )

    client_id = os.getenv("INITIATOR_MT_IAS_CLIENT_ID", "")
    agent_base_url = os.getenv("AGENT_PUBLIC_URL", "").rstrip("/")
    agent_url = f"{agent_base_url}/api/a2a-agent"

    logger.info(
        f"Building SCI App2App config: facilitatorUrl={facilitator_url}, "
        f"clientId={client_id}, agentUrl={agent_url}"
    )

    return {
        "credentials": {
            "outboundCommunication": {
                "oauth2ResourceIndicator": {
                    "url": agent_url,
                    "tokenServiceUrl": facilitator_url,
                    "clientId": client_id,
                    "protectedResources": ["agent-api-access"],
                }
            },
            "inboundCommunication": {
                "oauth2ResourceIndicator": {
                    "clientId": client_id,
                    "protectedResources": ["sap-internal"],
                }
            },
        }
    }


def handle_config_pending(notification_data: Dict[str, Any]) -> Dict[str, Any]:
    """
    Handle the CONFIG_PENDING state (Step 2) of the SCI App2App integration.

    Extracts the partner's bi-directional oauth2ResourceIndicator configuration
    from assignedTenant.configuration.
    """
    assigned = notification_data.get("assignedTenant", {})
    assigned_config = assigned.get("configuration")

    if not assigned_config:
        raise ValueError(
            "assignedTenant.configuration is required in CONFIG_PENDING step"
        )

    credentials = assigned_config.get("credentials", {})
    outbound = credentials.get("outboundCommunication", {})
    inbound = credentials.get("inboundCommunication", {})

    if "oauth2ResourceIndicator" not in outbound:
        raise ValueError(
            "assignedTenant.configuration.credentials.outboundCommunication"
            ".oauth2ResourceIndicator is required"
        )

    partner_outbound = outbound["oauth2ResourceIndicator"]
    partner_config: Dict[str, Any] = {
        "url": partner_outbound.get("url", ""),
        "tokenServiceUrl": partner_outbound.get("tokenServiceUrl", ""),
        "clientId": partner_outbound.get("clientId", ""),
        "protectedResources": partner_outbound.get("protectedResources", []),
    }

    logger.info(
        f"Partner outbound: url={partner_config['url']}, "
        f"clientId={partner_config['clientId']}, "
        f"protectedResources={partner_config['protectedResources']}"
    )

    if "oauth2ResourceIndicator" in inbound:
        partner_inbound = inbound["oauth2ResourceIndicator"]
        partner_config["inbound"] = {
            "clientId": partner_inbound.get("clientId", ""),
            "protectedResources": partner_inbound.get("protectedResources", []),
        }
        logger.info(
            f"Partner inbound: clientId={partner_inbound.get('clientId')}, "
            f"protectedResources={partner_inbound.get('protectedResources')}"
        )

    logger.info("CONFIG_PENDING handling complete — partner config extracted")
    return partner_config
