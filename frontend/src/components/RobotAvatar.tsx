import avatar from '../assets/robot-avatar.svg'

export function RobotAvatar({ className, alt = '' }: { className?: string; alt?: string }) {
  return <img className={className ? `mark ${className}` : 'mark'} src={avatar} width={24} height={24} alt={alt} />
}
