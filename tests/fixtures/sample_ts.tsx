import { useState } from "react";
import { formatDate } from "../utils/date";

interface UserCardProps {
  name: string;
  email?: string;
  age: number | null;
}

export function UserCard({ name, email, age }: UserCardProps) {
  const [expanded, setExpanded] = useState(false);

  const displayAge = age !== null ? age.toString() : "Unknown";

  return (
    <div>
      <h2>{name}</h2>
      {email && <p>{email}</p>}
      <p>Age: {displayAge}</p>
    </div>
  );
}

export function formatUser(name: string, role?: string): string {
  return role ? `${name} (${role})` : name;
}

type Theme = "light" | "dark";

export const DEFAULT_THEME: Theme = "light";
