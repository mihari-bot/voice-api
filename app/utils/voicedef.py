import json
import logging
import os
import shutil
from pathlib import Path
from typing import Dict, Any, Optional
from dulwich import porcelain

class VoicedefManager:
    def __init__(self, logger: logging.Logger, data_dir: str = "data/voicedef"):
        self.logger = logger
        self.data_dir = Path(data_dir)
        self.remote_dir = self.data_dir / "remote"
        self.local_dir = self.data_dir / "local"
        
        # Ensure base data directory exists, but don't force local/remote creation here
        self.data_dir.mkdir(parents=True, exist_ok=True)

    def sync_remote(self, repo_url: str):
        """
        Sync the remote voicedef repository.
        Force overwrite the remote directory.
        """
        self.logger.info(f"Syncing remote voicedef from {repo_url}...")
        
        try:
            # If the remote directory exists, we delete it to ensure a fresh clone (force overwrite)
            if self.remote_dir.exists():
                self.logger.info(f"Removing existing remote directory at {self.remote_dir} for fresh sync...")
                shutil.rmtree(self.remote_dir)
            
            self.remote_dir.mkdir(parents=True, exist_ok=True)

            self.logger.info(f"Cloning {repo_url} to {self.remote_dir}...")
            # We use depth=1 for faster cloning if supported, but porcelain.clone doesn't directly support it easily
            porcelain.clone(repo_url, str(self.remote_dir))
            self.logger.info("Remote voicedef synced successfully.")
        except Exception as e:
            # If it's an empty repo or any other error, we log and continue
            self.logger.warning(f"Failed to sync remote voicedef (it might be empty or unreachable): {e}")
            # Ensure the directory exists anyway
            self.remote_dir.mkdir(parents=True, exist_ok=True)

    def load_roles(self, local_path: Optional[str] = None) -> Dict[str, Any]:
        """
        Load roles from both remote and local directories.
        Returns a dictionary of roles.
        """
        all_roles = {}

        # 1. Load from remote (lower priority, can be overridden by local)
        remote_roles = self._load_from_dir(self.remote_dir)
        all_roles.update(remote_roles)

        # 2. Load from default local_dir
        local_roles = self._load_from_dir(self.local_dir)
        all_roles.update(local_roles)

        # 3. Load from custom local_path if provided
        if local_path and os.path.exists(local_path):
            custom_local_roles = self._load_from_dir(Path(local_path))
            all_roles.update(custom_local_roles)

        return all_roles

    def _load_from_dir(self, directory: Path) -> Dict[str, Any]:
        """
        Load roles from a directory. 
        Expected format:
        - Any .json files: { "role_name": { "ref_audio": "relative/path/to/wav", "ref_text": "..." } }
        - refs/: directory containing audio files
        """
        all_roles_in_dir = {}
        
        if not directory.exists():
            return {}

        # Look for all .json files in the directory
        for json_file in directory.glob("*.json"):
            try:
                with open(json_file, "r", encoding="utf-8") as f:
                    roles_data = json.load(f)
                
                if not isinstance(roles_data, dict):
                    continue

                # Resolve relative paths for ref_audio
                for role_name, role_config in roles_data.items():
                    if not isinstance(role_config, dict):
                        continue
                    
                    ref_audio = role_config.get("ref_audio")
                    if ref_audio:
                        # Resolve relative to the directory where the .json file is
                        abs_audio_path = (directory / ref_audio).resolve()
                        role_config["ref_audio"] = str(abs_audio_path)
                    
                    all_roles_in_dir[role_name] = role_config
            except Exception as e:
                self.logger.error(f"Error loading roles from {json_file}: {e}")
        
        return all_roles_in_dir
