###############################################################################
#
# Licensed Materials - Property of IBM
#
# (C) Copyright IBM Corp. 2024. All Rights Reserved.
#
# US Government Users Restricted Rights - Use, duplication or
# disclosure restricted by GSA ADP Schedule Contract with IBM Corp.
#
###############################################################################
import inspect
import os
from urllib.parse import urlparse

import toml

from ..gather.gather import GatherOptions
from ..utilities.prerequisites_utilites import gather_var


# Class for silent option for all deployment scripts i.e deployoperator, cleanupdeployment, upgradeOperator , loadimages
class SilentGatherOptions(GatherOptions):
    # Default path for env file
    _envfile_path = os.path.join(os.getcwd(), "silent_config",
                                 "silent_install_cleandeployment.toml")
    _error_list = []

    def __init__(self, logger, envfile_path=_envfile_path, script_type="cleanup", dev=False, tls_verify=True):

        super().__init__(logger=logger, console=None, script_type=script_type, dev=dev)

        self._envfile_path = envfile_path
        # Setting it to true so the gather class can accordingly skip the menu based questions
        self._silent_mode = True
        self._tls_verify = tls_verify
        try:
            self._envfile = toml.loads(open(self._envfile_path, encoding="utf-8").read())
        except Exception as e:
            self._logger.exception(
                f"Exception from silent.py script - error loading {self._envfile_path} file -  {str(e)}")

    # method to output all variables to dict
    def to_dict(self):
        return {
            "namespace": self._namespace,
            "platform": self._platform,
            "private_catalog": self._private_catalog,
            "private_registry": self._private_registry,
            "private_registry_host": self._private_registry_host,
            "private_registry_port": self._private_registry_port,
            "private_registry_full_server": self._private_registry_full_server,
            "private_registry_username": self._private_registry_username,
            "private_registry_password": self._private_registry_password,
            "private_registry_ssl_enabled": self._private_registry_ssl_enabled,
            "private_registry_ssl_cert": self._private_registry_ssl_cert,
            "entitlement_key": self._entitlement_key,
            "components": self._components,
            "accept_license": self._accept_license,
            "sensitive_collect": self._sensitive_collect,
            "error_list": self._error_list
        }


    def silent_parse_mustgather_operator_file(self):
        self.silent_namespace()
        self.silent_collect_sensitive_info()
        self.silent_mustgather_components()


    # method to parse the file
    def parse_envfile(self):
        try:
            self.silent_platform()
            self.silent_namespace()

            # self.error_check()

        except Exception as e:
            self._logger.exception(
                f"Exception from silent.py script in {inspect.currentframe().f_code.co_name} function -  {str(e)}")

    # Function to read platform information from toml file
    def silent_platform(self):
        self._logger.info("Gather platform details")
        try:
            platform = gather_var(key="PLATFORM", valid_values=[1, 2], _logger=self._logger, _envfile=self._envfile,
                                  _error_list=self._error_list)
            if platform is not None:
                if platform:
                    self._platform = self.Platform(platform).name
                    self._logger.info(f"Platform selected: {self._platform}")
            else:
                self.error_check()
        except Exception as e:
            self._logger.exception(
                f"Exception from silent.py script in {inspect.currentframe().f_code.co_name} function -  {str(e)}")

    # Function to read namespace information from toml file
    def silent_namespace(self):
        namespace = self._envfile.get("NAMESPACE")
        super().collect_namespace(namespace)
        self._namespace = super().namespace

    def silent_license_model(self, version_data=None):
        self._logger.info("Gather license model details")
        license_accept = gather_var(key="LICENSE_ACCEPT", valid_values=True, _logger=self._logger, _envfile=self._envfile,
                                    _error_list=self._error_list)
        if not license_accept:
            self._error_list.append(
                f"ERROR with LICENSE_ACCEPT in silent mode configuration {self._envfile_path} file - License must be accepted to proceed with installation")
            self.error_check()
        self._accept_license = license_accept

        # LICENSE_TYPE: "Essentials", "Premium", or "CP4BA". Defaults to "Essentials" if absent.
        license_type = self._envfile.get("LICENSE_TYPE", "Essentials")
        _valid = ("Essentials", "Premium", "CP4BA")
        if license_type not in _valid:
            self._error_list.append(
                f"ERROR with LICENSE_TYPE in silent mode configuration {self._envfile_path} file - "
                f"Must be one of 'Essentials', 'Premium', or 'CP4BA', got {license_type!r}")
            self.error_check()
        self._license_model = license_type
        # Derive the CR-level license value used by upgrade_deployment:
        #   "fncm" for Essentials/Premium, "cp4ba" for CP4BA
        self._selected_license = "cp4ba" if license_type.upper() == "CP4BA" else "fncm"
        self._logger.info(f"License model set from silent config: {self._license_model!r} → CR value: {self._selected_license!r}")

    def silent_collect_sensitive_info(self):
        collected_sensitive = gather_var(key="COLLECT_SENSITIVE_DATA", _logger=self._logger, _envfile=self._envfile, _error_list=self._error_list)
        super().collect_sensitive_data(collected_sensitive)
        self._sensitive_collect = super().sensitive_collect

    def silent_mustgather_components(self):
        genai_connector = gather_var(key="GENAI_CONNECTOR", _logger=self._logger, _envfile=self._envfile,
                                     _error_list=self._error_list)

        if genai_connector is not None and genai_connector is True:
            super().components.add("genai_connector")

    def silent_parse_upgrade_variables(self):
        """Parse the three keys from silent_install_upgradedeployment.toml.

        Reads LICENSE_TYPE, NAMESPACE, and APPLY_CR.  Platform and registry
        settings are not relevant for a deployment upgrade (the operator and
        images are already present on the cluster).
        """
        # LICENSE_TYPE → derive the CR-level value ("fncm" or "cp4ba")
        license_type = self._envfile.get("LICENSE_TYPE", "Essentials")
        _valid = ("Essentials", "Premium", "CP4BA")
        if license_type not in _valid:
            self._error_list.append(
                f"ERROR with LICENSE_TYPE in silent mode configuration "
                f"{self._envfile_path} file - "
                f"Must be one of 'Essentials', 'Premium', or 'CP4BA', got {license_type!r}")
            self.error_check()
        self._license_model = license_type
        self._selected_license = "cp4ba" if license_type.upper() == "CP4BA" else "fncm"
        self._logger.info(
            f"License type set from silent config: {self._license_model!r} "
            f"→ CR value: {self._selected_license!r}")

        # NAMESPACE
        self.silent_namespace()

        # APPLY_CR (default True — upgrade always applies the CR unless explicitly disabled)
        self._apply_cr = self._envfile.get("APPLY_CR", True)

    # Function to parse private registry info from silent install file
    def silent_parse_private_registry_info(self):

        private_reg_hostname_full = self._envfile.get("PRIVATE_REGISTRY_URL")
        # Parse the remaining private registry url
        # Split hostname into scheme, server, context and port using urlparse
        if "://" not in private_reg_hostname_full:
            private_reg_hostname_full_shema = "//" + private_reg_hostname_full
        else:
            private_reg_hostname_full_shema = private_reg_hostname_full

        private_reg_parts = urlparse(private_reg_hostname_full_shema, scheme="https")

        self._private_registry_full_server = private_reg_hostname_full
        self._private_registry_host = private_reg_parts.hostname

        # If no port is provided, default to 443 for https and 80 for http
        # Use 443 if no schema is provided
        private_reg_scheme = private_reg_parts.scheme
        if private_reg_parts.port is None:
            if private_reg_parts.scheme == "http":
                self._private_registry_port = 80
            else:
                self._private_registry_port = 443
        else:
            self._private_registry_port = private_reg_parts.port

        if private_reg_parts.path != "":
            self._private_registry_path = private_reg_parts.path.strip('/')

        # Optional. None means "not set": load_images.py and deploy_operator.py then default to keep path.
        # Config validation accepts quoted booleans ("false", "no", "0"), so normalise here;
        # otherwise a string value would be silently ignored downstream.
        _flatten = self._envfile.get("PRIVATE_REGISTRY_FLATTEN_PATH")
        if isinstance(_flatten, str):
            _flatten = {"true": True, "yes": True, "on": True, "1": True,
                        "false": False, "no": False, "off": False, "0": False}.get(_flatten.strip().lower())
        self._private_registry_flatten_path = _flatten

        self._private_registry_username = self._envfile.get("PRIVATE_REGISTRY_USERNAME")
        self._private_registry_password = self._envfile.get("PRIVATE_REGISTRY_PASSWORD")
        if self._private_registry_full_server == "" or self._private_registry_full_server is None:
            self._error_list.append(
                f"ERROR with PRIVATE REGISTRY URL in silent mode configuration {self._envfile_path} file - Field Cannot be Empty")

        if self._private_registry_username == "" or self._private_registry_full_server is None:
            self._error_list.append(
                f"ERROR with PRIVATE REGISTRY USER in silent mode configuration {self._envfile_path} file - Field Cannot be Empty")

        if self._private_registry_password == "" or self._private_registry_full_server is None:
            self._error_list.append(
                f"ERROR with PRIVATE REGISTRY PASSWORD in silent mode configuration {self._envfile_path} file -  Field Cannot be Empty")
        self._private_registry_ssl_enabled = self._envfile.get("PRIVATE_REGISTRY_SSL_ENABLED")
        if self._private_registry_ssl_enabled:
            if not self._tls_verify:
                self._private_registry_ssl_cert = self._envfile.get("PRIVATE_REGISTRY_SSL_CRT_PATH")
                if self._private_registry_ssl_cert == "" or self._private_registry_full_server is None:
                    self._error_list.append(
                        f"ERROR with PRIVATE REGISTRY SSL CRT PATH in silent mode configuration {self._envfile_path} file -  Field Cannot be Empty if SSL is Enabled")


    # method to parse load images silent install file
    def silent_parse_load_images_file(self, airgap=False, verify=True):
        # Images are always pulled from IBM ICR — read entitlement key.
        self._entitlement_key = self._envfile.get("ENTITLEMENT_KEY")
        if not self._entitlement_key:
            self._error_list.append(
                f"ERROR with ENTITLEMENT KEY in silent mode configuration {self._envfile_path} file - Field Cannot be Empty")
            self.error_check()
            return

        # Destination registry is always required.
        self.silent_parse_private_registry_info()

        if airgap:
            self._all_channels = gather_var(key="MIRROR_ALL_CHANNELS", valid_values=[True, False], _logger=self._logger, _envfile=self._envfile,
                                            _error_list=self._error_list)

        if self._error_list:
            self.error_check()
            return

        # Verify both source and destination credentials only when needed
        # (skipped for 'generate' which only reads local files).
        if verify:
            self.collect_verify_entitlement_key()
            self.collect_verify_private_registry()


    def silent_parse_deploy_operator_file(self, validate=True, version_data=None):
        self.silent_license_model(version_data)
        self._entitlement_key = self._envfile.get("ENTITLEMENT_KEY")
        private_registry = self._envfile.get("PRIVATE_REGISTRY", False)
        self._private_registry = private_registry
        # Mirror configuration: airgapped, the cluster redirects pulls through an
        # ImageDigestMirrorSet.
        self._mirror_config = bool(self._envfile.get("MIRROR_CONFIG", False)) and not private_registry
        self._mirror_registry = ""
        if self._mirror_config:
            # The registry the images are mirrored to; mirror always keeps the image path.
            self._mirror_registry = (self._envfile.get("PRIVATE_REGISTRY_URL") or "").strip()
            self._private_registry_flatten_path = False

        if private_registry:
            self.silent_parse_private_registry_info()

            if self._error_list:
                self.error_check()
            else:
                self.collect_verify_private_registry()
            self._logger.info("Silent mode: airgapped deployment - entitlement key skipped")
        elif self._mirror_config:
            self._logger.info("Silent mode: airgapped deployment (MIRROR_CONFIG) - entitlement key skipped")
        else:
            if self._entitlement_key == "" or self._entitlement_key is None:
                self._error_list.append(
                    f"ERROR with ENTITLEMENT KEY in silent mode configuration {self._envfile_path} file -  Field Cannot be Empty if a private registry is not used")
                self.error_check()
            elif validate:
                self.collect_verify_entitlement_key()
        self.silent_namespace()
        self._private_catalog = not (self._envfile.get("GLOBAL_CATALOG", False))

    def silent_print_deployment_options(self):

        self._logger.info("namespace-", self._namespace)
        self._logger.info("platform-", self._platform)
        self._logger.info("podman present-", super()._podman_available)
        self._logger.info("oc logged in", super()._ocp_logged_in)
        return_dict = {
            "namespace": self._namespace,
            "platform": self._platform,
            "podman present": super()._podman_available,
            "Cluster connection": super()._ocp_logged_in
        }

    @property
    def cleanup_usage_metering(self):
        return self._envfile.get("CLEANUP_USAGE_METERING", False)

    def error_check(self):
        if len(self._error_list) > 0:
            for error in self._error_list:
                self._logger.error(error)
            exit()
